"""One client after another over the same registry, and the Codex that outlives them (A86).

A `CodexThread` is one thread of the shared app-server. It goes on whether a client follows it or
not: what it does is told to the client that has resumed it, and kept for the next one, which it
answers as Codex does. A `Client` is the Codex side of one daemon from its start to its stop, in the
daemon's order.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.codex.daemon import approvals, joining, rpc
from rc_client.agents.codex.daemon import session as session_module
from rc_client.agents.codex.daemon.session import CodexDaemonSession
from rc_client.models import now_ms
from rc_client.sessions import carry_over
from tests.fake_codex_daemon import FakeDaemon
from tests.test_codex_daemon_sessions import THREAD, Harness, indexed, settle, thread_row

TURN_KINDS = ("turn_started", "turn_completed")
# What Codex answers about a thread that it is putting away.
CLOSING = "thread is closing; try again in a moment"


class CodexThread:
    """What Codex does on one thread, and what it says of it to a client that comes back."""

    def __init__(self, daemon: FakeDaemon) -> None:
        self.daemon = daemon
        self.turns: list[dict[str, Any]] = []
        self.entries: list[dict[str, Any]] = []
        # Its history, which has an item once it has ended, in the order of the ends.
        self.written: list[dict[str, Any]] = []
        # What it waits for a person with, by the number of the request.
        self.asking: dict[Any, tuple[str, dict[str, Any]]] = {}
        # The other threads `thread/read` tells of.
        self.others: dict[str, dict[str, Any]] = {}
        # What a resume says the thread is set to.
        self.settings = {"model": "gpt-5.4-codex", "reasoningEffort": "medium"}
        # Whether it tells again of everything under way to a client that resumes it, and whether
        # it asks it at once for what it waits for.
        self.tells_again = True
        self.asks_at_once = True
        # How Codex keeps its history, which it says whenever it answers about the thread.
        self.history_mode: str | None = "paginated"
        self._archived = False
        self._loaded = True
        self._prompts = 0
        self._follower = 0
        daemon.responder = self._answer

    # ------------------------------------------------------------ what it does

    @property
    def active(self) -> bool:
        return bool(self.turns) and self.turns[-1]["status"] == "inProgress"

    async def begins(self, turn_id: str, asked_in: str = "") -> None:
        self._begin(turn_id, asked_in)
        await self._status("active")
        await self._tell("turn/started", turn=self.turns[-1])

    async def ends(
        self, status: str = "completed", reason: str | None = None, kind: str | None = None
    ) -> None:
        turn = self._end(status)
        if reason is not None:
            turn["error"] = {"message": reason, "codexErrorInfo": kind}
        self.daemon.errors["turn/steer"] = "no active turn to steer"
        await self._status("idle")
        await self._tell("turn/completed", turn=turn)

    async def starts(self, item: dict[str, Any], at: int | None = None) -> None:
        times = {"startedAtMs": at or now_ms(), "completedAtMs": None}
        item |= times
        turn = self.turns[-1]
        self.entries.append({"turnId": turn["id"], "item": item, **times})
        await self._tell(
            "item/started", item=item, turnId=turn["rootTurnId"], startedAtMs=times["startedAtMs"]
        )

    async def finishes(self, item_id: str, **fields: Any) -> None:
        entry = self._entry(item_id)
        ended = {"completedAtMs": entry["completedAtMs"] or now_ms()}
        if entry["completedAtMs"] is None:
            self.written.append(entry)
        entry["item"] |= {**fields, **ended}
        entry |= ended
        await self._tell("item/completed", item=entry["item"], turnId=entry["turnId"], **ended)

    async def writes(self, item_id: str, delta: str) -> None:
        """Some more of a message, which the history never has before it is whole."""
        await self._adds(item_id, "text", "item/agentMessage/delta", delta)

    async def prints(self, item_id: str, delta: str) -> None:
        """Some more of what a command prints."""
        await self._adds(item_id, "aggregatedOutput", "item/commandExecution/outputDelta", delta)

    async def says(self, item_id: str, text: str) -> None:
        """A message from its beginning to its end."""
        await self.starts(message(item_id))
        await self.writes(item_id, text)
        await self.finishes(item_id)

    async def reads(self, text: str, client_id: str | None = None) -> None:
        """It takes a prompt in, which it then shows on its timeline."""
        self._prompts += 1
        item = prompt(f"prompt-{self._prompts}", text, client_id)
        await self.starts(item)
        await self.finishes(item["id"])

    async def reviews(self, turn_id: str, asked_in: str) -> None:
        """A review begins, in a turn of its own inside the one it is asked for in.

        That one is not listed before it has ended, and the review's own one never with an end.
        """
        await self._shows(asked_in, {"type": "enteredReviewMode", "id": f"in-{turn_id}"})
        await self.begins(turn_id, asked_in)
        await self.reads("Review the changes.")

    async def finds(self, text: str) -> None:
        """What a review has come to, which ends it: that is the other turn's."""
        turn = self.turns[-1]
        said = {**message(f"found-{turn['id']}"), "text": text}
        for item in ({"type": "exitedReviewMode", "id": f"out-{turn['id']}", "review": text}, said):
            await self._shows(turn["rootTurnId"], item)
        await self.ends()

    async def ends_unheard(self) -> None:
        """The word that a turn has ended is lost, and that the thread rests is all there is."""
        self._end("completed")
        await self._status("idle")

    async def asks(self, request_id: int, method: str, params: dict[str, Any]) -> None:
        params = {"threadId": THREAD, "turnId": self.turns[-1]["id"], **params}
        self.asking[request_id] = (method, params)
        if self._followed:
            await self.daemon.ask(request_id, method, params)

    async def asks_again(self, request_id: int) -> None:
        """A request that is open still goes to the client that follows the thread now."""
        await self.daemon.ask(request_id, *self.asking[request_id])

    async def hears(self) -> dict[str, Any]:
        """The answer to one of its requests, which is open no more."""
        answer = await asyncio.wait_for(self.daemon.answers.get(), timeout=2)
        del self.asking[answer["id"]]
        await self._tell("serverRequest/resolved", requestId=answer["id"])
        return answer

    async def is_archived(self) -> None:
        """Somebody archives it, which ends it for every client."""
        self._archived = True
        refusal = f"session {THREAD} is archived. Run `codex unarchive {THREAD}`"
        self.daemon.errors["thread/resume"] = refusal
        if self.daemon.followed:
            await self.daemon.notify("thread/archived", {"threadId": THREAD})

    async def is_put_away(self) -> None:
        """Nobody has followed it for a while."""
        self._loaded = False
        await self.daemon.unload(THREAD)

    async def is_answered_elsewhere(self, request_id: int) -> None:
        del self.asking[request_id]
        await self._tell("serverRequest/resolved", requestId=request_id)

    # ----------------------------------------------------------- what it answers

    def row(self) -> dict[str, Any]:
        status = {"type": "active" if self.active else "idle"}
        return thread_row(status=status, historyMode=self.history_mode)

    def _answer(self, method: str, params: dict[str, Any]) -> Any:
        match method:
            case "thread/resume":
                return self._resumed()
            case "thread/read":
                asked = str(params["threadId"])
                thread = self.others.get(asked) or self.row() | {"turns": self.turns}
                return {"thread": thread}
            case "thread/list":
                # The history has other threads, or what it leaves out would say nothing.
                other = thread_row("t-other", cwd="/elsewhere")
                return {"data": [other, *([] if self._archived else [self.row()])]}
            case "thread/loaded/list":
                there = self._loaded and not self._archived
                return {"data": [*([THREAD] if there else []), *self.others]}
            case "thread/turns/list":
                return _page(self.turns, params)
            case "thread/items/list":
                return _page(self.written, params)
            case "turn/start":
                return self._started(params)
            case "turn/steer":
                return {"turnId": params["expectedTurnId"]}
            case "turn/interrupt":
                return self._interrupted()
        return None

    def _resumed(self) -> dict[str, Any]:
        """Right behind the answer comes what is under way once more, and then the open requests."""
        self._follower, self._loaded = self.daemon.connections, True
        open_still = self.asking.items() if self.asks_at_once else ()
        self.daemon.replays = [(key, *asked) for key, asked in open_still]
        under_way = [entry for entry in self.entries if entry["completedAtMs"] is None]
        self.daemon.after["thread/resume"] = [
            (
                "item/started",
                {
                    "threadId": THREAD,
                    "turnId": entry["turnId"],
                    "item": dict(entry["item"]),
                    "startedAtMs": entry["startedAtMs"],
                },
            )
            for entry in (under_way if self.tells_again else [])
        ]
        return {"thread": self.row(), "approvalPolicy": "on-request", **self.settings}

    def _started(self, params: dict[str, Any]) -> dict[str, Any]:
        """A prompt begins a turn, or joins the one under way."""
        self.daemon.after["turn/start"] = []
        if not self.active:
            self._begin(f"turn-{len(self.turns) + 1}")
            self.daemon.after["turn/start"] = [
                ("turn/started", {"threadId": THREAD, "turn": self.turns[-1]})
            ]
        return {"turn": self.turns[-1]}

    def _interrupted(self) -> dict[str, Any]:
        turn = self._end("interrupted")
        self.daemon.errors["turn/steer"] = "no active turn to steer"
        self.daemon.after["turn/interrupt"] = [
            ("turn/completed", {"threadId": THREAD, "turn": turn})
        ]
        return {}

    # ------------------------------------------------------------------ inside

    def _begin(self, turn_id: str, asked_in: str = "") -> None:
        begun = {"status": "inProgress", "startedAt": now_ms() // 1000, "completedAt": None}
        self.turns.append({"id": turn_id, "rootTurnId": asked_in or turn_id, **begun})
        self.daemon.errors.pop("turn/steer", None)

    def _end(self, status: str) -> dict[str, Any]:
        """The turn that is over now."""
        turn = self.turns[-1]
        if turn["rootTurnId"] != turn["id"]:
            turn["status"] = "interrupted"
            turn = {**turn, "id": turn["rootTurnId"]}
            self.turns.append(turn)
        turn |= {"status": status, "completedAt": now_ms() // 1000, "durationMs": 1200}
        return turn

    async def _shows(self, turn_id: str, item: dict[str, Any]) -> None:
        """An item that has ended as it begins."""
        times = {"startedAtMs": now_ms(), "completedAtMs": now_ms()}
        entry = {"turnId": turn_id, "item": item | times, **times}
        self.entries.append(entry)
        self.written.append(entry)
        for stage in ("item/started", "item/completed"):
            await self._tell(stage, item=entry["item"], turnId=turn_id, **times)

    def _entry(self, item_id: str) -> dict[str, Any]:
        return next(entry for entry in self.entries if entry["item"]["id"] == item_id)

    async def _adds(self, item_id: str, field: str, method: str, delta: str) -> None:
        entry = self._entry(item_id)
        entry["item"][field] = (entry["item"].get(field) or "") + delta
        await self._tell(method, itemId=item_id, turnId=entry["turnId"], delta=delta)

    @property
    def _followed(self) -> bool:
        """Whether the client that is connected now has resumed the thread."""
        return self.daemon.followed and self._follower == self.daemon.connections

    async def _status(self, word: str) -> None:
        """Every client hears of a thread's status, whether it follows the thread or not."""
        if self.daemon.followed:
            params = {"threadId": THREAD, "status": {"type": word}}
            await self.daemon.notify("thread/status/changed", params)

    async def _tell(self, method: str, **params: Any) -> None:
        if self._followed:
            await self.daemon.notify(method, {"threadId": THREAD, **params})


def _page(rows: list[dict[str, Any]], params: dict[str, Any]) -> dict[str, Any]:
    """One page of a listing, the latest first."""
    assert params["sortDirection"] == "desc"
    begin = int(params.get("cursor") or 0)
    end = begin + int(params["limit"])
    return {
        "data": list(reversed(rows))[begin:end],
        "nextCursor": str(end) if end < len(rows) else None,
    }


# ------------------------------------------------------------------- the items


def message(item_id: str) -> dict[str, Any]:
    return {"type": "agentMessage", "id": item_id, "text": ""}


def command(item_id: str, line: str) -> dict[str, Any]:
    return {
        "type": "commandExecution",
        "id": item_id,
        "command": line,
        "cwd": "/repo",
        "status": "inProgress",
        "aggregatedOutput": None,
    }


def subagent(item_id: str, thread_id: str) -> dict[str, Any]:
    """The row by which a thread says that it has started a subagent."""
    return {
        "type": "subAgentActivity",
        "id": item_id,
        "kind": "started",
        "agentThreadId": thread_id,
        "agentPath": "/root/review",
    }


def prompt(item_id: str, text: str, client_id: str | None) -> dict[str, Any]:
    content = [{"type": "text", "text": text, "text_elements": []}]
    return {"type": "userMessage", "id": item_id, "clientId": client_id, "content": content}


def leave_to_run(item_id: str, line: str) -> tuple[str, dict[str, Any]]:
    """A request for a person's word on a command."""
    return approvals.COMMAND_METHOD, {
        "itemId": item_id,
        "command": line,
        "cwd": "/repo",
        "availableDecisions": ["accept", "cancel"],
    }


# ------------------------------------------------------------------ the clients


class Client(Harness):
    """The Codex side of one daemon, from its start to its stop."""

    def __init__(self, folder: Path, daemon: FakeDaemon) -> None:
        super().__init__(folder, daemon)
        self.terminals.cwds = set()
        # What the first hello says of the session.
        self.said: dict[str, Any] = {}
        self.runs = False

    async def load(self) -> None:
        """What the last client left comes back before Codex is spoken to."""
        self.runs = True
        self.hub.load()
        await self.hub.take_up()
        if THREAD in self.hub.entries:
            self.said = self.shown()

    async def reach(self) -> None:
        """Connect to Codex, whose index is read after that."""
        await self.load()
        assert await self.service.start("/bin/codex")

    async def start(self) -> None:
        await self.load()
        await indexed(self)

    async def stop(self) -> None:
        """Stop in the order of `Daemon._stop_parts`."""
        if not self.runs:
            return
        self.runs = False
        self.hub.begin_close()
        await self.hub.come_to_rest()
        await self.service.quiesce()
        self.hub.write_down()
        written = {name for name, entry in self.hub.entries.items() if self.hub.written_down(entry)}
        said = len(self.frames)
        await self.service.stop()
        await self.hub.close()
        self.close()
        late = [frame for frame in self.frames[said:] if frame.get("session_id") in written]
        assert late == [], "the record says something else"

    @property
    def runner(self) -> CodexDaemonSession:
        runner = self.hub.entry(THREAD).runner
        assert isinstance(runner, CodexDaemonSession)
        return runner

    async def caught_up(self) -> None:
        """Wait until the thread has been joined and its cards are settled."""
        await settle(lambda: self.hub.entry(THREAD).runner is not None)
        joining = self.runner.joining
        if joining is not None:
            await asyncio.wait_for(asyncio.shield(joining), timeout=5)

    async def send(self, request_id: str, text: str, mode: str = "auto") -> dict[str, Any]:
        params = {"id": request_id, "session_id": THREAD, "text": text, "mode": mode}
        said: dict[str, Any] = await self.hub.send(params)
        return said

    async def allow(self, card: dict[str, Any]) -> None:
        params = {"session_id": THREAD, "request_id": card["request_id"], "option_id": "allow"}
        await self.hub.approve(params)

    # ------------------------------------------------------------ what is shown

    def shown(self) -> dict[str, Any]:
        """The session as a hello lists it now."""
        return self.hub.entry(THREAD).session.to_dict()

    def told(self, *kinds: str) -> list[dict[str, Any]]:
        """The events of these kinds, in order."""
        return [
            frame["event"]
            for frame in self.frames
            if frame.get("type") == "session.event" and frame["event"]["kind"] in kinds
        ]

    def endings(self) -> list[tuple[str, str]]:
        return [(each["turn_id"], each["stop_reason"]) for each in self.told("turn_completed")]

    def words(self) -> str:
        """What the apps have added up from the pieces of messages they were sent."""
        pieces = [each for each in self.told("assistant_text") if not each["done"]]
        return "".join(each["delta"] for each in pieces)

    async def card(self, count: int = 1) -> dict[str, Any]:
        """The latest card that has come up, once there have been so many."""
        await settle(lambda: len(self._cards()) >= count)
        return self._cards()[-1]

    def _cards(self) -> list[dict[str, Any]]:
        return [each for each in self.told("approval", "question") if each["status"] == "pending"]


class CodexMachine:
    """The computer both clients run on."""

    def __init__(self, folder: Path, daemon: FakeDaemon) -> None:
        self.folder = folder
        self.daemon = daemon
        self.thread = CodexThread(daemon)
        self.clients: list[Client] = []

    def next_client(self) -> Client:
        client = Client(self.folder, self.daemon)
        self.clients.append(client)
        return client

    async def client(self) -> Client:
        """Start the next client."""
        client = self.next_client()
        await client.start()
        return client

    async def at_work(self) -> Client:
        """A client with a turn under way that an app began."""
        client = await self.client()
        await client.send("m-1", "mend the tests")
        await self.thread.reads("mend the tests")
        await settle(lambda: client.shown()["state"] == "running")
        return client

    async def in_a_terminal(self) -> Client:
        """A client that follows a turn somebody began in a terminal."""
        client = await self.beside_a_terminal()
        await self.thread.begins("turn-1")
        await self.thread.reads("mend the tests", client_id="tui-1")
        await settle(lambda: bool(client.told("user_message")))
        return client

    async def beside_a_terminal(self) -> Client:
        """Start the next client while a terminal is open in the folder."""
        client = self.next_client()
        client.terminals.cwds = {"/repo"}
        await client.start()
        return client

    async def close(self) -> None:
        for client in self.clients:
            await client.stop()


@pytest.fixture
async def codex(
    tmp_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[CodexMachine]:
    """A computer whose client is replaced while the shared app-server goes on."""
    daemon = FakeDaemon(socket_dir / "codex.sock")
    await daemon.start()
    monkeypatch.setenv("RC_CODEX_DAEMON_SOCKET", str(daemon.path))
    # The stand-in lives in this very process; the real one has one of its own.
    monkeypatch.setattr(rpc, "goes_on_without_us", lambda connection: True)
    monkeypatch.setattr(carry_over, "SERVICE_POLL", 0.01)
    monkeypatch.setattr(session_module, "ASKED_AGAIN", 0.3)
    monkeypatch.setattr(joining, "WAIT_FIRST", 0.02)
    machine = CodexMachine(tmp_path, daemon)
    try:
        yield machine
    finally:
        await machine.close()
        await daemon.stop()
