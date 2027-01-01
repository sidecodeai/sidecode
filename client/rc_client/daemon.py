"""The daemon: agent discovery, the gateway link, the session hub and mirroring."""

from __future__ import annotations

import asyncio
import contextlib
import platform
import signal
import socket
from collections.abc import Awaitable, Callable, Iterator
from functools import partial
from typing import Any

from . import __version__, attachments, uploads
from . import config as config_module
from .agents import announced, budget
from .agents.codex.daemon.service import CodexDaemonService
from .agents.codex.runtime import resolve_binary as resolve_codex
from .agents.grok.runtime import resolve_binary as resolve_grok
from .agents.grok.service import GrokLeaderService
from .agents.pi import paths as pi_paths
from .agents.pi.link import PiExtensionServer
from .agents.pi.service import PiExtensionService
from .agents.registry import (
    AGENT_IDS,
    AgentService,
    DetectContext,
    detect_all,
    detect_one,
    service_for,
)
from .agents.startup import AgentStartup
from .channel import paths as channel_paths
from .channel.mcp_config import write_mcp_config
from .channel.settings import write_settings
from .child_env import scrub_parent_secrets
from .config import Config
from .device_update import STARTS_WORK, DeviceUpdate
from .errors import AgentStarting, RcError, Stopping
from .files import find_file, parse_ask, read_piece
from .fs import list_dirs, make_dir, merge_recents
from .gateway import GatewayLink, Handler
from .git import git_info
from .instance_lock import InstanceLock, lock_path
from .logging_setup import logger
from .looplag import watch_loop_lag
from .models import AgentInfo
from .registry import Registry
from .rounds import ROUND_LIMIT, run_round
from .sessions.attach import AttachServer
from .sessions.command_lines import looking
from .sessions.hub import SessionHub
from .sessions.mirror import MirrorService
from .sessions.own_commands import command_name, may_only_look
from .sessions.past import PastSessions
from .terminal import TerminalManager

log = logger("rc_client.daemon")

AGENT_REFRESH_INTERVAL = 900.0
# How long the first hello of a run waits for the first scan to say which terminals still hold
# their sessions. The scan runs while the link connects, so this is the most it can cost.
FIRST_SCAN_WAIT = 3.0
# How long the first hello of a device's first run on this build waits for its agents, with no
# list from an earlier run to say instead: inside the 15 s the gateway gives a hello.
FIRST_AGENTS_WAIT = 10.0
# How long a stop has until what the next daemon goes on from is written down, whatever is still
# coming to rest (A86): launchd kills a daemon twelve seconds after it was asked to stop.
RECORD_WAIT = 8.0
# How long a request that acts through an agent may wait, in all, for that agent to start after a
# restart and for its shared daemon to be reached. The native apps give a request 20 s, and what it
# does then takes its own time: a Close may wait 8 s for a CLI to quit. Past it the request is
# refused and never run.
AGENT_START_WAIT = 10.0
# The requests that act through an agent. Each waits for its own agent to start rather than fail;
# nothing else waits, a history read least of all.
AGENT_REQUESTS = frozenset(
    {
        "session.create",
        "session.send",
        "session.stop",
        "session.approve",
        "session.answer",
        "session.set",
        "session.commands",
        "session.command",
        "session.takeover",
        "session.archive",
        "session.delete",
        "session.open",
        "device.sessions",
    }
)
# Those of them that name the agent themselves: there is no session yet, or not one the device has.
NAMES_ITS_AGENT = frozenset({"session.create", "session.open", "device.sessions"})
# The requests that change what the device keeps of a session without its agent. Like those above
# they are refused once the daemon stops: the next one goes on from what this one writes down (A86).
RECORD_REQUESTS = frozenset({"session.queue_remove", "session.resume_set", "session.resume_cancel"})


class Daemon:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.instance_lock = InstanceLock(lock_path())
        self.registry = Registry(config_module.database_path())
        self.agents: list[AgentInfo] = []
        self.hub = SessionHub(self.registry, self._publish, config.device_id, lambda: self.agents)
        self.hub.claude_sources = config.claude.setting_sources
        self.codex = CodexDaemonService(self.hub, __version__, self._codex_mode_changed)
        self.hub.codex_daemon = self.codex
        self.grok = GrokLeaderService(self.hub)
        self.hub.grok_leader = self.grok
        self.mirror = MirrorService(
            self.hub, config.mirror, codex_daemon=self.codex, grok_leader=self.grok
        )
        self.attach = AttachServer(channel_paths.socket_path(), self.hub)
        # A40: the terminals the shim started, which the hub types into.
        self.hub.ptys = self.attach.ptys
        self.pi = PiExtensionService(self.hub)
        self.hub.pi_extensions = self.pi
        self.pi_socket = PiExtensionServer(pi_paths.socket_path(), self.pi)
        self.past = PastSessions(self.hub)
        self.uploads = uploads.Uploads()
        self.terminals = TerminalManager(self._publish, enabled=config.terminal.enabled)
        self.updates = DeviceUpdate(self.hub, self.terminals, self._publish)
        self.link = GatewayLink(
            config.device_ws_url,
            config.device_token,
            hello=self._hello,
            handlers=self._handlers(),
            signals={"preferences": self._preferences},
            on_ready=self._on_ready,
            proxy=config.proxy,
        )
        self.hub.link_up = lambda: self.link.connected
        self.hub.link_room = self.link.room
        self.hub.offer = self.link.offer
        self.hub.may_act = self._may_act
        self.hub.waits_for_update = self.updates.holds
        self._greeted = False
        # What the last hello or `agents.updated` of this run said the agents are, once one has.
        self._said: list[dict[str, Any]] | None = None
        # What the last run detected, said by a hello that comes before this run's detection.
        self._last_detected: list[dict[str, Any]] = []
        # What the agents' plugins keep running beside their sessions, once each agent has started.
        self._services: list[AgentService] = []
        # Every agent starts on its own once the link is up, and a request waits for its own alone.
        self._startup = AgentStartup(
            detect=self._detect_one,
            found=self._found,
            changed=self._agents_changed,
            before={
                "codex": lambda: self.codex.start(resolve_codex()),
                "grok": lambda: self.grok.ensure(resolve_grok()),
            },
            after={agent: partial(self._after_start, agent) for agent in AGENT_IDS},
        )
        self._refresh_task: asyncio.Task[None] | None = None
        self._lag_task: asyncio.Task[None] | None = None
        self._sweep_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------- lifecycle

    async def run(self) -> None:
        # Before anything binds, unlinks or dials: a second daemon on this home
        # would delete the first one's sockets, as it starts and as it exits.
        await self._claim_home()
        started = False
        try:
            # A stop that comes during the start waits for its end: what the last daemon left is
            # gone once it is taken up, and only a shutdown writes it down again (A86).
            with _told_to_stop() as stop:
                await self._start()
                started = True
                await stop.wait()
        finally:
            if started:
                await self.shutdown()

    async def _start(self) -> None:
        scrub_parent_secrets()
        self.hub.load()
        # Amendment A35: the resumes the device owes, read back before anything
        # can publish a session, so a restart does not lose one.
        self.hub.resumes.load()
        self._last_detected = announced.load(self.registry)
        self._seed_agents()
        # A86: the sessions that went on without a daemon are what the last one left, before
        # anything can speak of them.
        await self.hub.take_up()
        # The bridges and terminal proxies of the CLIs that outlived the last daemon have been
        # dialling back since it went.
        await self._prepare_attachment()
        # The link waits for none of the agents. Reaching the shared Codex daemon, joining the
        # Grok leader and asking every CLI what it offers took minutes on a loaded machine with a
        # long history, and the device is reachable without them: a request that needs one waits
        # for that one instead (`AGENT_REQUESTS`).
        self._startup.start()
        log.info("device daemon starting", device=self.config.device_id)
        # Before the link, so the first scan runs while it connects and the first hello can say
        # which terminals still hold their sessions.
        self.mirror.start()
        self.link.start()
        self.hub.resumes.start()
        # A58: the processes of the sessions the device holds stop after 30 minutes unused.
        self.hub.idle.start()
        self._refresh_task = asyncio.create_task(self._refresh_loop(), name="agent-refresh")
        self._lag_task = asyncio.create_task(watch_loop_lag(), name="loop-lag")
        self._sweep_task = asyncio.create_task(self._sweep_loop(), name="attachment-sweep")

    async def _claim_home(self) -> None:
        """Hold this home's single-instance lock, or refuse to run beside the daemon that does.

        A filesystem that cannot lock is no reason to stay down: the daemon then
        runs as it did before there was a lock, and says so.
        """
        try:
            await self.instance_lock.acquire()
        except OSError as exc:
            log.warning("single-instance lock unavailable", error=str(exc))

    async def _prepare_attachment(self) -> None:
        """Publish the files the shim points at and open the channel socket.

        None of it is fatal: without them the device simply cannot attach to
        terminal sessions, and everything else keeps working.
        """
        try:
            write_mcp_config()
            write_settings()
            await self.attach.start()
        except OSError as exc:
            log.warning("terminal attachment unavailable", error=str(exc))
        try:
            await self.pi_socket.start()
        except OSError as exc:
            log.warning("pi attachment unavailable", error=str(exc))

    def _seed_agents(self) -> None:
        """Act through what the last run found for an agent that needs no service, until asked.

        Claude and pi are a CLI each, and what they offered when the daemon last stopped is what
        they offer now, so a request for one need not wait for it to be asked again. Codex and
        Grok are not: which runner a request gets depends on their daemon and their leader.
        """
        decoded = [announced.decode(item) for item in self._last_detected]
        self.agents = [
            info
            for info in decoded
            if info is not None and not self._startup.needs_service(info.agent)
        ]

    def _may_act(self, agent: str) -> bool:
        """Whether something may act through `agent` now: it has started, or it needs no service
        and the last run's answer stands in for this run's."""
        if self._startup.started(agent):
            return True
        return not self._startup.needs_service(agent) and any(
            info.agent == agent for info in self.agents
        )

    async def _detect_one(self, agent: str) -> AgentInfo | None:
        return await detect_one(agent, self._detect_context())

    def _found(self, agent: str, info: AgentInfo | None) -> None:
        """One agent has started: the hub acts through what it said from now on."""
        known = {each.agent: each for each in self.agents}
        if info is None:
            known.pop(agent, None)
        else:
            known[agent] = info
        self.agents = [known[each] for each in AGENT_IDS if each in known]

    async def _after_start(self, agent: str) -> None:
        """What follows an agent's start, which nothing waits for.

        An agent whose plugin keeps a service beside its sessions has it started, and the messages
        the last daemon left in Up next go out (A86). Withdrawing the Codex sessions that are not
        the device's comes last (A59).
        """
        service = await service_for(agent)
        if service is not None and not self.hub.closing:
            await service.start(self.hub, partial(self._refresh_agent, agent), self.config.mirror)
            self._services.append(service)
        self.hub.carry_over.agent_started(agent)
        if agent == "codex":
            await self.codex.prune_foreign()

    async def _refresh_agent(self, agent: str) -> None:
        """An agent's service learnt something its detection reports: the agent is asked again."""
        self._found(agent, await self._detect_one(agent))
        await self._agents_changed()

    async def _detected(self, agents: list[AgentInfo]) -> None:
        """A detection of every agent: keep it, and say it when it is news."""
        self.agents = agents
        await self._agents_changed()

    async def _agents_changed(self) -> None:
        """Say the agents when they are news, and keep them once every one has started."""
        listed = self._agent_list()
        if self._startup.done:
            announced.save(self.registry, listed)
            log.info(
                "agents detected",
                agents=",".join(each.agent for each in self.agents if each.available),
            )
        if self._said is not None and listed != self._said:
            self._said = listed
            await self._publish({"type": "agents.updated", "agents": listed})

    def _agent_list(self) -> list[dict[str, Any]]:
        """The agents a hello lists: what this run has found, and the last run's for the rest."""
        listed = {each.agent: each.to_dict() for each in self.agents}
        for item in self._last_detected:
            agent = item.get("agent")
            if isinstance(agent, str) and agent not in listed and not self._startup.started(agent):
                listed[agent] = item
        return [listed[each] for each in AGENT_IDS if each in listed]

    async def _first_hello_wait(self) -> None:
        """Give the first scan, and a detection no earlier run has made, `FIRST_SCAN_WAIT`.

        Both run while the link connects. A device with a list from its last run says that one
        rather than wait (`_agent_list`); one without would tell the gateway it has no agents.
        """
        scan = self.mirror.wait_settled(FIRST_SCAN_WAIT)
        if self._last_detected:
            settled = await scan
        else:
            settled, _ = await asyncio.gather(scan, self._startup.wait_all(FIRST_AGENTS_WAIT))
        if not settled:
            log.warning(
                "first hello sent before the first terminal scan settled", waited=FIRST_SCAN_WAIT
            )

    async def shutdown(self) -> None:
        # Before the channel socket goes: a bridge that closes from here on is this daemon's own
        # doing, and its CLI is still there. Nothing new starts in any session either.
        self.hub.begin_close()
        try:
            await self._stop_parts()
        finally:
            # Whatever became of the parts: what a part leaves behind ends with the process, but
            # what the registry has not written by then is lost.
            try:
                self.registry.close()
            finally:
                # Last: a daemon waiting for this home binds the moment it is let go, and
                # the sockets above must be gone by then or their unlink would take its own.
                self.instance_lock.release()

    async def _stop_parts(self) -> None:
        """Stop everything this daemon runs, each part whatever became of the ones before it.

        First what acts on the sessions comes to rest, and what the next daemon goes on from is
        written down (A86): a message that is going in needs its bridge, and the last rows of a
        transcript their reader. The agents and their services follow, which can take long, and
        a service manager kills a daemon that takes too long.
        """
        # Should the first of them take that long, there is a record all the same. One that is
        # written once they have come to rest takes its place.
        early = asyncio.get_running_loop().call_later(RECORD_WAIT, self.hub.write_down)
        try:
            await self._come_to_rest()
        finally:
            early.cancel()
        await self._stop_part("carry-over", self._write_down)
        for service in self._services:
            await self._stop_part("agent-service", service.stop)
        self._services.clear()
        for name, stop in (
            ("codex", self.codex.stop),
            ("grok", self.grok.stop),
            ("sessions", self.hub.close),
            ("pi-socket", self.pi_socket.stop),
            ("terminals", self.terminals.stop),
            ("gateway-link", self.link.stop),
            ("sign-off", self._sign_off),
        ):
            await self._stop_part(name, stop)

    async def _come_to_rest(self) -> None:
        """Stop what acts on the sessions, so that they stay as they are written down."""
        await self._stop_part("agent-startup", self._startup.stop)
        for name in ("_refresh_task", "_lag_task", "_sweep_task"):
            task: asyncio.Task[None] | None = getattr(self, name)
            if task is not None:
                await self._stop_part(task.get_name(), partial(_end, task))
                setattr(self, name, None)
        for name, stop in (
            ("self-update", self.updates.stop),
            ("resume-scheduler", self.hub.resumes.stop),
            ("requests", self.hub.come_to_rest),
            ("terminal-mirror", self.mirror.stop),
            ("codex-events", self.codex.quiesce),
            ("channel-socket", self.attach.stop),
        ):
            await self._stop_part(name, stop)

    async def _write_down(self) -> None:
        self.hub.write_down()

    async def _sign_off(self) -> None:
        self.hub.sign_off()

    @staticmethod
    async def _stop_part(name: str, stop: Callable[[], Awaitable[None]]) -> None:
        # Run like a round of a loop: one that fails, or is cancelled by something it waited for,
        # is logged, and the next part is stopped all the same.
        failure = "a part of the daemon did not stop as it should"
        await run_round(stop, log, failure, limit=None, stopping=name)

    async def _refresh_loop(self) -> None:
        while True:
            await asyncio.sleep(AGENT_REFRESH_INTERVAL)
            await run_round(self._redetect, log, "agent re-detection failed", limit=ROUND_LIMIT)

    async def _redetect(self) -> None:
        """Ask every agent what it offers now, and say it when it is news."""
        agents = await detect_all(self._detect_context())
        if [info.to_dict() for info in agents] != [info.to_dict() for info in self.agents]:
            await self._detected(agents)

    async def _sweep_loop(self) -> None:
        """Keep the files of messages within their age and size, from start-up on (A49, A78).

        A failure is reported by type alone: what a file error says names the
        file, and the file is something the person sent.
        """
        while True:
            try:
                await asyncio.to_thread(attachments.sweep, keep=self.hub.waiting_files())
                await asyncio.to_thread(uploads.sweep, self.hub.waiting_uploads())
            except Exception as exc:
                log.warning("attachment sweep failed", error=type(exc).__name__)
            await asyncio.sleep(attachments.SWEEP_INTERVAL)

    async def _codex_mode_changed(self) -> None:
        """The shared daemon appeared: apps learn about it through `agents.updated`."""
        await self._detected(await detect_all(self._detect_context()))

    async def _publish(self, frame: dict[str, Any]) -> None:
        await self.link.send(frame)

    async def _on_ready(self) -> None:
        # The scan is what the gateway backfills from, so a failure to say what is queued must not
        # cost it, and the two things to say do not depend on each other.
        for announce in (self.hub.clear_stale_queues, self.hub.republish_queues):
            try:
                await announce()
            except Exception:
                log.exception("telling the gateway about the Up next queues failed")
        await self.mirror.scan_once()

    async def _hello(self) -> dict[str, Any]:
        self.updates.new_link()
        # Once: a reconnect has the answer already, or has waited for it.
        if not self._greeted:
            self._greeted = True
            await self._first_hello_wait()
        self._said = self._agent_list()
        hello = {
            "client_build": self.updates.build,
            "name": self.config.name or socket.gethostname(),
            "platform": "macos" if platform.system() == "Darwin" else "linux",
            "hostname": socket.gethostname(),
            "arch": "arm64" if platform.machine() in {"arm64", "aarch64"} else "x86_64",
            "agents": self._said,
            "sessions": self.hub.snapshot(),
            "terminal": self.config.terminal.enabled,
            "files": self.config.files.enabled,
            "uploads": True,
            "update_notify": True,
        }
        if self.updates.installing:
            # The link came back before the restart did, so the update goes on (A86).
            hello["updating"] = True
        return hello

    # -------------------------------------------------------------- handlers

    def _handlers(self) -> dict[str, Any]:
        handlers = self._requests()
        for kind in AGENT_REQUESTS:
            handlers[kind] = self._after_agent(kind, handlers[kind])
        for kind in RECORD_REQUESTS:
            handlers[kind] = self._until_the_stop(handlers[kind])
        # Around the wait for the agent: what waits there is work that has been asked for.
        for kind in STARTS_WORK:
            handlers[kind] = self.updates.starting(handlers[kind])
        return handlers

    def _until_the_stop(self, handler: Handler) -> Handler:
        async def handle(frame: dict[str, Any]) -> dict[str, Any]:
            if self.hub.closing:
                raise Stopping
            return await handler(frame)

        return handle

    def _after_agent(self, kind: str, handler: Handler) -> Handler:
        """The handler, once the agent the request acts through has started.

        Without it a request would find no agent to act through, or Codex's fallback path for a
        thread the shared daemon may be serving. One that waits `AGENT_START_WAIT` in vain is
        refused and never run, so an app that has given up on it never sees it carried out later.
        """

        async def handle(frame: dict[str, Any]) -> dict[str, Any]:
            budget.allow(AGENT_START_WAIT)
            await self._arrived(kind, frame)
            agent = self._acting_agent(kind, frame)
            if (
                agent is not None
                and not self._may_act(agent)
                and not await self._startup.wait(agent, budget.left(AGENT_START_WAIT))
            ):
                raise AgentStarting(agent)
            return await self._until_the_stop(handler)(frame)

        return handle

    async def _arrived(self, kind: str, frame: dict[str, Any]) -> None:
        """What a request does as it arrives, before it waits for its agent.

        The session is the person's from now on, so withdrawing what is not the device's leaves it
        alone (A59); and their message or command cancels a resume that falls due while it waits,
        as it would have before there was anything to wait for (A35). A command that may only look
        is left to the hub, which knows whether it does (A82).
        """
        session_id = frame.get("session_id")
        if not isinstance(session_id, str) or session_id not in self.hub.entries:
            return
        self.hub.note_app_request(session_id)
        looks = looking(frame) if kind == "session.send" else may_only_look(command_name(frame))
        if kind in {"session.send", "session.command"} and not looks:
            await self.hub.resumes.cancelled_by_person(session_id)

    def _acting_agent(self, kind: str, frame: dict[str, Any]) -> str | None:
        """The agent a request acts through: the one it names, or its session's."""
        if kind in NAMES_ITS_AGENT:
            agent = frame.get("agent")
            return agent if isinstance(agent, str) else None
        entry = self.hub.entries.get(str(frame.get("session_id") or ""))
        return entry.session.agent if entry is not None else None

    def _requests(self) -> dict[str, Any]:
        return {
            "session.create": self.hub.create,
            "session.send": self.hub.send,
            "session.stop": self.hub.stop,
            "session.approve": self.hub.approve,
            "session.answer": self.hub.answer,
            "session.set": self.hub.set_options,
            "session.history": self.hub.history,
            "session.block": self.hub.block,
            "session.file": self._session_file,
            "session.commands": self.hub.commands,
            "session.command": self.hub.command,
            "session.queue_remove": self.hub.queue_remove,
            "session.resume_set": self.hub.resumes.set_request,
            "session.resume_cancel": self.hub.resumes.cancel_request,
            "session.takeover": self.hub.takeover,
            "session.archive": self.hub.archive,
            "session.delete": self.hub.delete,
            "session.open": self.past.open,
            "terminal.open": self.terminals.open,
            "terminal.input": self.terminals.input,
            "terminal.resize": self.terminals.resize,
            "terminal.attach": self.terminals.attach,
            "terminal.close": self.terminals.close,
            "terminal.detach": self.terminals.detach,
            "device.dirs": self._device_dirs,
            "device.mkdir": self._device_mkdir,
            "device.git": self._device_git,
            "device.upload": self.uploads.piece,
            "device.upload_cancel": self.uploads.cancel,
            "device.agents": self._device_agents,
            "device.sessions": self.past.listing,
            "device.update": self.updates.request,
        }

    async def _preferences(self, frame: dict[str, Any]) -> None:
        """The account's switches, after `hello_ack` and on every change (A35)."""
        preferences = frame.get("preferences")
        preferences = preferences if isinstance(preferences, dict) else {}
        await self.hub.resumes.set_enabled(bool(preferences.get("resume_after_limit")))

    async def _device_dirs(self, params: dict[str, Any]) -> dict[str, Any]:
        recents = merge_recents(self._session_recents())
        return await asyncio.to_thread(list_dirs, params.get("path"), recents)

    async def _session_file(self, params: dict[str, Any]) -> dict[str, Any]:
        """A77: a piece of a file an agent named, for the person to look at in an app."""
        if not self.config.files.enabled:
            raise RcError("unsupported", "this device does not show files")
        entry = self.hub.entry(str(params.get("session_id") or ""))
        ask = parse_ask(params)
        path = await find_file(ask.path, entry.session.cwd)
        return await asyncio.to_thread(read_piece, path, ask.offset, ask.modified)

    async def _device_mkdir(self, params: dict[str, Any]) -> dict[str, Any]:
        """A37: make one folder where a session will work, and list it."""
        path = params.get("path")
        name = params.get("name")
        if not isinstance(path, str) or not isinstance(name, str):
            raise RcError("bad_request", "path and name are required")
        recents = merge_recents(self._session_recents())
        return await asyncio.to_thread(make_dir, path, name, recents)

    def _session_recents(self) -> list[tuple[str, int]]:
        return [
            (entry.session.cwd, entry.session.updated_at)
            for entry in self.hub.entries.values()
            if entry.session.cwd
        ]

    async def _device_git(self, params: dict[str, Any]) -> dict[str, Any]:
        path = str(params.get("path") or "")
        if not path:
            raise RcError("bad_request", "path is required")
        return await git_info(path)

    async def _device_agents(self, params: dict[str, Any]) -> dict[str, Any]:
        agents = await detect_all(self._detect_context(limits=True))
        # This reply is the only frame that carries quota (A33). What the device
        # stores is what it publishes, so it keeps the accounts without their
        # windows: otherwise every reply would look like news to the refresh
        # loop and `agents.updated` would follow each one. An agent that has
        # started keeps this run's answer: this detection may have begun before
        # it did, and would say Codex has no daemon when it has one.
        known = {info.agent: info for info in self.agents}
        for info in agents:
            if info.agent not in known or not self._startup.started(info.agent):
                known[info.agent] = info.without_limits()
        self.agents = [known[agent] for agent in AGENT_IDS if agent in known]
        return {"agents": [info.to_dict() for info in agents]}

    def _detect_context(self, limits: bool = False) -> DetectContext:
        """What detection needs from the daemon, and quota only when asked."""
        ready = self.codex.ready
        return DetectContext(
            codex_daemon_ready=ready,
            limits=limits,
            codex_rate_limits=self.codex.rate_limits if limits and ready else None,
            grok_billing=self.grok.billing if limits else None,
            proxy=self.config.proxy,
            claude_sources=self.config.claude.setting_sources,
        )


@contextlib.contextmanager
def _told_to_stop() -> Iterator[asyncio.Event]:
    """An event that is set when the process is asked to stop.

    Outside this a signal does what it does to any process, so a second one cuts a stop short.
    """
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    installed: list[signal.Signals] = []
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(signal_number, stop.set)
        except (NotImplementedError, RuntimeError, ValueError):
            continue
        installed.append(signal_number)
    try:
        yield stop
    finally:
        for signal_number in installed:
            with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                loop.remove_signal_handler(signal_number)


async def _end(task: asyncio.Task[None]) -> None:
    """Cancel one of the daemon's own tasks and wait until it is gone."""
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
