"""What this device offers for the Codex CLI, and how one of its sessions is built."""

from __future__ import annotations

from ... import __version__
from ...errors import AgentStarting, RcError
from ...models import AgentInfo, Choice, Command
from .. import budget
from ..base import SessionRunner
from ..past import OpenedSession, PastPage, PastQuery
from ..registry import CloseSpec, CommandsSpec, DetectContext, PastSpec, RenameSpec, RunnerSpec
from . import account, ending, naming, past, reports, runtime
from . import commands as slash
from .adapter import CodexRunner
from .daemon.rpc import handshake_ok
from .daemon.transport import socket_exists
from .holding import terminal_holding as terminal_holding
from .models import ModelCatalog, catalog_cache

AGENT = "codex"
# How long a runner waits for the shared daemon to be reached when no request set an
# allowance (`budget`), as for a resume (A35).
ATTEMPT_WAIT = 10.0

PERMISSION_MODES = [
    Choice("untrusted", "Ask for everything"),
    Choice("on-request", "Ask when needed"),
    Choice("never", "Never ask"),
]
CAPABILITIES = [
    "interrupt",
    "queue",
    "steer",
    "history",
    "worktree",
    "attachments",
    "effort",
    "commands",
    "queue_commands",
    # A81: `thread/list` on the daemon, or the rollouts on disk.
    "past_sessions",
    # A55: `thread/name/set` on the daemon, or on the runner's own connection.
    "rename",
    # A61: SIGTERM to the TUI holding the thread, when the device can name it.
    "close_terminal",
]


async def daemon_ready() -> bool:
    """A real handshake, not a file-exists check: A11 defines `attach_ready` that way."""
    if not socket_exists():
        return False
    return await handshake_ok(__version__)


async def detect(context: DetectContext) -> AgentInfo:
    path = runtime.resolve_binary()
    version = await runtime.probe_version(path) if path else None
    catalog = await catalog_cache.get(path) if path else None
    known = context.codex_daemon_ready
    ready = await daemon_ready() if known is None else known
    accounts = await account.detect(context.limits, context.codex_rate_limits) if path else None
    return AgentInfo(
        agent=AGENT,
        available=bool(path),
        version=version,
        path=path,
        models=list(catalog.models) if catalog else [],
        default_model=catalog.default_model if catalog else None,
        permission_modes=list(PERMISSION_MODES),
        default_permission_mode="on-request",
        efforts=list(catalog.efforts) if catalog else [],
        default_effort=catalog.default_effort if catalog else None,
        speeds=list(catalog.speeds) if catalog else [],
        capabilities=list(CAPABILITIES),
        attach="daemon",
        attach_ready=ready,
        shared_interrupt=True,
        shared_settings=True,
        shared_attachments=True,
        accounts=accounts,
    )


async def commands(spec: CommandsSpec) -> list[Command]:
    """The table a session offers before anything is running (A27).

    Codex's list is fixed, so an app can draw the menu without waking the agent.
    """
    return slash.offline()


async def skills(spec: CommandsSpec) -> str:
    """The skills of a session with nothing running, which that table does not hold (A82)."""
    daemon = spec.codex_daemon
    if daemon is None or not daemon.ready:
        return "Codex is not connected here; its skills are listed once the session is open"
    result = await daemon.client.request("skills/list", {"cwds": [spec.session.cwd]})
    return reports.skills_text(result.get("data"))


async def past_sessions(spec: PastSpec, query: PastQuery) -> PastPage:
    """A81: the threads the daemon lists, or those with a rollout on disk (`past.py`)."""
    return await past.page(spec.codex_daemon, query)


async def open_past(spec: PastSpec, session_id: str) -> OpenedSession | None:
    return await past.open_session(spec.codex_daemon, session_id)


async def build_runner(spec: RunnerSpec) -> SessionRunner:
    daemon = spec.codex_daemon
    if (
        daemon is not None
        and not daemon.ready
        and (spec.entry.carried is not None or not await daemon.settled(budget.left(ATTEMPT_WAIT)))
    ):
        # The daemon is being reached, and may be serving this thread, or has a turn in it that the
        # last client left (A86): an app-server of the device's own beside it would be a second
        # writer of the same rollout.
        raise AgentStarting("codex")
    if daemon is not None and daemon.ready:
        return daemon.session_for(spec.entry, spec.resume)
    if not spec.info.path:
        raise RcError("agent_unavailable", "codex is not installed on this device")
    session = spec.session
    catalog: ModelCatalog = await catalog_cache.get(spec.info.path)
    return CodexRunner(
        spec.channel,
        binary=spec.info.path,
        cwd=session.cwd,
        catalog=catalog,
        model=session.model,
        permission_mode=session.permission_mode,
        effort=session.effort,
        speed=session.speed,
        thread_id=spec.resume,
        on_turn_end=spec.on_turn_end,
        on_session_id=spec.on_session_id,
    )


async def rename(spec: RenameSpec) -> str:
    """A55: `thread/name/set` on whichever app-server serves the thread."""
    return await naming.rename_thread(spec)


async def close_terminal(spec: CloseSpec) -> bool:
    """A61: end the TUI a terminal runs the thread in (`ending.py`)."""
    return await ending.close_terminal(spec)
