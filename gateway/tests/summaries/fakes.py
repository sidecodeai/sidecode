"""Stand-ins for the project summaries' surroundings: the hub, the index, a policy, a model.

The tool and the service are driven here without a gateway. ``FakeHost`` answers ``session.history``
as a computer does, forwards from ``after_seq`` a page at a time, and records every request.
``FakePolicy`` gives every account ``FakeModel``, which answers each call from a script and
records what it was sent. Time is a ``VirtualClock`` the test moves, so an interval, a back-off or a
deadline is crossed without waiting for it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from rc_gateway.board.llm import Completion, Message
from rc_gateway.devices import DeviceRecord
from rc_gateway.index import IndexedSession
from rc_gateway.mcp.tools.account import Account
from rc_gateway.mcp.tools.projects import get_project_summary
from rc_gateway.summaries.around import Around
from rc_gateway.summaries.overview import Kept
from rc_gateway.summaries.prompt import OVERVIEW_SYSTEM, SESSION_SYSTEM
from rc_gateway.summaries.service import SummaryService
from rc_gateway.summaries.store import STORE_FILE, SummaryRow, SummaryStore

from ..board.fakes import person, reply
from ..conftest import VirtualClock, session_summary

Event = dict[str, Any]
Frame = dict[str, Any]

DEVICE = "c5efb1ec-2912-4619-90f7-93b5172fd712"
OTHER_DEVICE = "7d3f4f0e-8a51-4a0e-9d57-0a7f2ad30c11"
SESSION = "ad2c9abb-4a1e-470a-835c-228778fc17f0"
SECOND = "b7c1d2e3-4a1e-470a-835c-228778fc17f1"
THIRD = "c9d8e7f6-4a1e-470a-835c-228778fc17f2"
OWNER = "ada"
FOLDER = "/work/shop"
#: A wall clock far from zero, so a millisecond timestamp looks like one.
START = 1_788_944_400.0
#: How long a test waits for something to happen: the store answers from a thread, and a busy
#: runner can be slow.
PATIENCE = 10.0


def summary_answer(text: str, **lists: Any) -> str:
    return json.dumps({"text": text, "progress": [], "conclusions": [], "attention": [], **lists})


class FakeHost:
    """The hub as the summaries see it, with the computers' sessions behind it."""

    def __init__(self) -> None:
        #: Session → (computer, account).
        self.owners: dict[str, tuple[str, str]] = {}
        self.online: set[str] = {DEVICE, OTHER_DEVICE}
        self.history: dict[str, list[Event]] = {}
        self.asks: list[Frame] = []
        #: What a history read does instead of answering: "error", "silent" or "large".
        self.failing: str | None = None
        #: Set to hold every history read until it is set.
        self.gate: asyncio.Event | None = None
        #: Called with each request right before its page is made, and right after that.
        self.on_read: Callable[[Frame], None] | None = None
        self.on_answer: Callable[[Frame], None] | None = None
        self.reading: dict[str, int] = {}
        self.most_reading = 0
        self.session_listeners: list[Callable[[IndexedSession], None]] = []
        self.session_drop_listeners: list[Callable[[str], None]] = []

    async def ask_device(self, device_id: str, request: Frame, timeout: float) -> Frame | None:
        self.asks.append(dict(request))
        self.reading[device_id] = self.reading.get(device_id, 0) + 1
        self.most_reading = max(self.most_reading, self.reading[device_id])
        try:
            if self.gate is not None:
                await self.gate.wait()
            else:
                await asyncio.sleep(0)
            if self.on_read is not None:
                self.on_read(request)
            page = self._page(device_id, request)
            if self.on_answer is not None:
                self.on_answer(request)
            return page
        finally:
            self.reading[device_id] -= 1

    def _page(self, device_id: str, request: Frame) -> Frame | None:
        if self.failing == "silent" or device_id not in self.online:
            return None
        if self.failing == "error":
            return {"type": "reply", "ok": False, "error": {"code": "internal"}}
        after, limit = request["after_seq"], request["limit"]
        events = sorted(self.history.get(request["session_id"], []), key=lambda e: e["seq"])
        newer = [event for event in events if event["seq"] > after]
        result: Frame = {"events": newer[:limit], "has_more": len(newer) > limit}
        if self.failing == "large" and limit > 50:
            result["padding"] = "x" * (4 * 1024 * 1024 + 1)
        return {"type": "reply", "ok": True, "result": result}

    async def session_account(self, session_id: str) -> tuple[str, str] | None:
        return self.owners.get(session_id)

    def device_online(self, device_id: str) -> bool:
        return device_id in self.online

    def cursors(self, session_id: str = SESSION) -> list[int]:
        """The ``after_seq`` of every page asked for of a session."""
        return [ask["after_seq"] for ask in self.asks if ask["session_id"] == session_id]


class FakeSessions:
    """The session index: what each session last said of itself, and how far it has gone."""

    def __init__(self) -> None:
        self.rows: dict[str, IndexedSession] = {}
        #: What happens each time the sessions are listed: before they are read, and once they
        #: were read, before whoever asked has them.
        self.before_list: Callable[[], None] | None = None
        self.after_list: Callable[[], Awaitable[None]] | None = None

    def put(self, session_id: str, /, **fields: Any) -> IndexedSession:
        known = self.rows.get(session_id)
        summary = {**known.summary, **fields} if known else fields
        indexed = IndexedSession(
            session_id=session_id,
            device_id=str(summary["device_id"]),
            state=str(summary["state"]),
            last_seq=int(summary["last_seq"]),
            marked=False,
            unseen=False,
            summary=summary,
        )
        self.rows[session_id] = indexed
        return indexed

    async def get(self, session_id: str) -> IndexedSession | None:
        await asyncio.sleep(0)
        return self.rows.get(session_id)

    async def list_sessions(self, *, device_ids: Sequence[str]) -> list[Frame]:
        await asyncio.sleep(0)
        if self.before_list is not None:
            self.before_list()
        found = [row.summary for row in self.rows.values() if row.device_id in device_ids]
        if self.after_list is not None:
            await self.after_list()
        return sorted(found, key=lambda item: int(item["updated_at"]), reverse=True)


class FakeComputers:
    def __init__(self) -> None:
        self.records: dict[str, DeviceRecord] = {}

    def add(self, device_id: str, username: str, name: str) -> None:
        self.records[device_id] = DeviceRecord(
            device_id=device_id,
            username=username,
            name=name,
            platform="macos",
            hostname=f"{name}.local",
            arch="arm64",
            client_version="0.1.0",
            created_at=int(START),
            last_seen=None,
        )

    async def get(self, device_id: str) -> DeviceRecord | None:
        return self.records.get(device_id)

    async def list_for_user(self, username: str) -> list[DeviceRecord]:
        return [record for record in self.records.values() if record.username == username]


_SUMMARY = re.compile(
    r"\A<summary>\n(.*)\n</summary>\n\n<conversation>\n(.*)\n</conversation>\Z", re.S
)
_SESSIONS = re.compile(r"\A<sessions>\n(.*)\n</sessions>\Z", re.S)


#: What a script says: the answer's text, the whole answer, or why there is none.
Scripted = str | Completion | Exception


@dataclass(frozen=True)
class SessionCall:
    """One call over a conversation: the summary the model was given, and the part to add."""

    known: Any
    conversation: str


class FakeModel:
    """Answers from two scripts, one per kind of call, and with a numbered text past their end."""

    def __init__(self) -> None:
        self.session_calls: list[SessionCall] = []
        self.overview_calls: list[str] = []
        self.session_script: list[Scripted] = []
        self.overview_script: list[Scripted] = []
        #: What it answers over a conversation in which a text occurs, whenever its turn is.
        self.session_answers: dict[str, str] = {}
        #: Holds the calls over a conversation in which a text occurs until its event is set.
        self.holding: dict[str, asyncio.Event] = {}
        #: Set to hold every call of a kind until it is set.
        self.session_gate: asyncio.Event | None = None
        self.overview_gate: asyncio.Event | None = None
        #: Called when a call of a kind was let through and is about to be answered.
        self.on_session: Callable[[], None] | None = None
        self.on_overview: Callable[[], None] | None = None
        #: A client that does not notice when a call is given up, and answers all the same.
        self.deaf = False
        self.active = 0
        self.most_active = 0
        self.closed = False

    async def complete(self, messages: Sequence[Message]) -> Completion:
        system, user = messages[0]["content"], messages[1]["content"]
        assert [message["role"] for message in messages] == ["system", "user"]
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        try:
            if system == SESSION_SYSTEM:
                return await self._session(user)
            assert system == OVERVIEW_SYSTEM
            return await self._overview(user)
        finally:
            self.active -= 1

    async def _session(self, user: str) -> Completion:
        match = _SUMMARY.match(user)
        assert match is not None, user[:200]
        self.session_calls.append(SessionCall(json.loads(match[1]), match[2]))
        number = len(self.session_calls)
        held = [gate for mark, gate in self.holding.items() if mark in match[2]]
        with contextlib.suppress(asyncio.CancelledError) if self.deaf else contextlib.nullcontext():
            await _held(held[0] if held else self.session_gate, self.on_session)
        known = [text for mark, text in self.session_answers.items() if mark in match[2]]
        default = known[0] if known else summary_answer(f"summary {number}")
        return _answered(self.session_script, default)

    async def _overview(self, user: str) -> Completion:
        match = _SESSIONS.match(user)
        assert match is not None, user[:200]
        self.overview_calls.append(match[1])
        number = len(self.overview_calls)
        await _held(self.overview_gate, self.on_overview)
        point = {"text": f"point {number}", "sessions": ["s1"]}
        default = summary_answer(f"overview {number}", progress=[point])
        return _answered(self.overview_script, default)

    async def close(self) -> None:
        self.closed = True


async def _held(gate: asyncio.Event | None, then: Callable[[], None] | None) -> None:
    if gate is not None:
        await gate.wait()
    else:
        await asyncio.sleep(0)
    if then is not None:
        then()


def _answered(script: list[Scripted], default: str) -> Completion:
    outcome = script.pop(0) if script else default
    if isinstance(outcome, Exception):
        raise outcome
    if isinstance(outcome, Completion):
        return outcome
    return Completion(outcome, input_tokens=1200, output_tokens=40)


class FakePolicy:
    """The deployment's policy: every account on the test's model, until the test has it say no."""

    def __init__(self, model: FakeModel) -> None:
        self.model = model
        #: What ``quick`` says of every account.
        self.reason: str | None = None
        #: What ``admit`` raises, in turn; it answers with the model for ``None`` and past the end.
        self.refusals: list[Exception | None] = []
        #: Set to hold ``admit`` until it is set.
        self.gate: asyncio.Event | None = None
        #: The accounts each was asked about, how many questions ``admit`` had at once at most, and
        #: how many of them were given up.
        self.quicks: list[str] = []
        self.admits: list[str] = []
        self.active = 0
        self.most_active = 0
        self.given_up = 0

    async def quick(self, username: str) -> str | None:
        self.quicks.append(username)
        return self.reason

    async def admit(self, username: str) -> FakeModel:
        self.admits.append(username)
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        try:
            await _held(self.gate, None)
        except asyncio.CancelledError:
            self.given_up += 1
            raise
        finally:
            self.active -= 1
        refused = self.refusals.pop(0) if self.refusals else None
        if refused is not None:
            raise refused
        return self.model

    async def close(self) -> None:
        await self.model.close()


@dataclass
class Rig:
    service: SummaryService
    host: FakeHost
    sessions: FakeSessions
    computers: FakeComputers
    model: FakeModel
    policy: FakePolicy
    clock: VirtualClock
    path: Path
    calls: list[asyncio.Task[Frame]] = field(default_factory=list)

    # ---- the computers' side ----

    def open(self, session_id: str = SESSION, *, username: str = OWNER, **fields: Any) -> None:
        """A session appears on a computer, open and held by a terminal."""
        device_id = str(fields.pop("device_id", DEVICE))
        now = int(self.clock.now * 1000) + len(self.sessions.rows)
        summary = session_summary(
            session_id,
            device_id,
            **{
                "cwd": FOLDER,
                "title": f"Session {session_id[:4]}",
                "control": "terminal",
                "created_at": now,
                "updated_at": now,
                **fields,
            },
        )
        self.host.owners[session_id] = (device_id, username)
        self.sessions.put(session_id, **summary)

    def say(self, *texts: str, session_id: str = SESSION) -> int:
        """The person says something and the agent answers, and so on; returns the last `seq`."""
        events = self.host.history.setdefault(session_id, [])
        for text in texts:
            seq = self.sessions.rows[session_id].last_seq + 1
            events.append(person(seq, text) if len(events) % 2 == 0 else reply(seq, text))
            self.sessions.put(session_id, last_seq=seq)
        return self.sessions.rows[session_id].last_seq

    def add(self, *events: Event, session_id: str = SESSION) -> None:
        """Store events as they are, and tell the index how far the session has gone."""
        self.host.history.setdefault(session_id, []).extend(events)
        known = self.sessions.rows[session_id].last_seq
        last = max([known, *(int(event["seq"]) for event in events)])
        self.sessions.put(session_id, last_seq=last)

    def change(self, session_id: str = SESSION, **fields: Any) -> None:
        """The computer reports a session: the index first, then the listeners, as the hub does."""
        indexed = self.sessions.put(session_id, **fields)
        for listener in list(self.host.session_listeners):
            listener(indexed)

    def remove(self, session_id: str = SESSION) -> None:
        """The session leaves the gateway."""
        self.sessions.rows.pop(session_id, None)
        self.host.owners.pop(session_id, None)
        for listener in list(self.host.session_drop_listeners):
            listener(session_id)

    # ---- the connected app's side ----

    async def ask(self, folder: str = FOLDER, *, username: str = OWNER, **arguments: Any) -> Frame:
        """One call of the tool."""
        state = SimpleNamespace(devices=self.computers, index=self.sessions, hub=self.host)
        account = Account(cast(Any, state), username)
        return await get_project_summary(account, self.service, {"folder": folder, **arguments})

    def asking(self, folder: str = FOLDER, **arguments: Any) -> asyncio.Task[Frame]:
        """One call of the tool, under way."""
        task = asyncio.create_task(self.ask(folder, **arguments))
        self.calls.append(task)
        return task

    # ---- time and the disk ----

    async def advance(self, seconds: float) -> None:
        await self.clock.advance(seconds)
        await settle()

    async def stored(self) -> dict[str, SummaryRow]:
        """The summaries on the disk, read as a gateway that starts would."""
        await settle()
        await written(self.service)
        store = SummaryStore(self.path)
        rows = await store.load()
        await store.close()
        return {row.session_id: row for row in rows}

    async def restart(self) -> None:
        """Stop the gateway and start it again on the same files."""
        await self.service.stop()
        self.service = _service(self)
        await self.service.start()


def _service(rig: Rig) -> SummaryService:
    return SummaryService(
        Around(rig.host, rig.sessions, lambda: rig.clock.now, rig.clock.sleep),
        SummaryStore(rig.path),
        rig.policy,
    )


async def make_rig(tmp_path: Path) -> Rig:
    """One account with a computer, and no sessions yet."""
    clock, model = VirtualClock(), FakeModel()
    clock.now = START
    rig = Rig(
        cast(Any, None),
        FakeHost(),
        FakeSessions(),
        FakeComputers(),
        model,
        FakePolicy(model),
        clock,
        tmp_path / STORE_FILE,
    )
    rig.computers.add(DEVICE, OWNER, "mac-studio")
    rig.service = _service(rig)
    await rig.service.start()
    return rig


async def talking_rig(tmp_path: Path, *folders: str) -> Rig:
    """One session per folder, each with something said in it."""
    rig = await make_rig(tmp_path)
    for session_id, folder in zip((SESSION, SECOND, THIRD), folders, strict=False):
        rig.open(session_id, cwd=folder)
        rig.say("a question", "an answer", session_id=session_id)
    return rig


def tell_three_parts(rig: Rig, session_id: str = SESSION) -> None:
    """A session of 60 messages, which take three model calls: "word 40 " is in the second."""
    rig.open(session_id)
    messages = [person(seq, f"word {seq} " + "x" * 4000) for seq in range(1, 61)]
    rig.add(*messages, session_id=session_id)


async def settle() -> None:
    """Let what is under way run until it waits.

    Counted in turns of the loop and not in time, so a runner that stalls gets as far as a quick
    one. What a thread does may take longer: a test waits for that with ``until`` or ``written``.
    """
    for _ in range(25):
        await asyncio.sleep(0.002)


async def written(service: SummaryService) -> None:
    """Wait for all the store was asked for so far, the deletions nobody waits for included."""
    await service._store._run(lambda: None)


async def until(check: Callable[[], bool]) -> None:
    deadline = asyncio.get_running_loop().time() + PATIENCE
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "it never happened"
        await asyncio.sleep(0.002)


async def done(task: Awaitable[Frame]) -> Frame:
    """A call's answer, which has to come without any more time passing on the test's clock."""
    return await asyncio.wait_for(task, PATIENCE)


def overviews(rig: Rig) -> list[Kept]:
    """Every overview in the gateway's memory."""
    shelves = [
        shelf for found in rig.service._overviews._shelves.values() for shelf in found.values()
    ]
    return [shelf.kept for shelf in shelves if shelf.kept is not None]


def outcomes(caplog: pytest.LogCaptureFixture, message: str) -> list[str]:
    """How each piece of work with that log line ended."""
    return [
        str(getattr(record, "fields", {})["outcome"])
        for record in caplog.records
        if record.getMessage() == message
    ]


def row_of(result: Frame, session_id: str = SESSION) -> Frame:
    """One session's row of a tool's result."""
    found = [row for row in result["sessions"] if row["id"] == session_id]
    assert len(found) == 1, [row["id"] for row in result["sessions"]]
    return cast(Frame, found[0])


def text_of(result: Frame) -> str | None:
    """What a tool's result says of the project as a whole, or ``None`` when it has no overview."""
    overview = result["untrusted"]["overview"]
    return None if overview is None else str(overview["text"])
