"""A slash command sent as a message: at once, or when its turn comes (amendment A85)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude.commands import COMPACT as OURS
from rc_client.errors import RcError
from rc_client.models import AgentInfo, Command
from rc_client.sessions import hub as hub_module
from rc_client.sessions.hub import SessionEntry, SessionHub
from tests.helpers import drain, drained, event_validator, load_fixture
from tests.test_hub import FakeRunner, add_session, build_hub

COMPACT = "/compact keep the plan"


class Agent(FakeRunner):
    """An agent with a few commands: `review` begins a turn, and the others none."""

    def __init__(self, entry: SessionEntry) -> None:
        super().__init__(entry.channel, steer=True)
        self.listed = [
            Command("compact", "Summarise", argument="instructions"),
            Command("review", "Review", argument="instructions", aliases=["check"]),
            Command("context", "What fills the context"),
        ]
        self.looks = 0
        self.refuses: dict[str, RcError] = {}
        self.says_why = False
        self.goes_on = False
        self.begins_late = False
        self.goes_through = asyncio.Event()
        self.goes_through.set()

    async def send(self, *message: Any, **more: Any) -> None:
        await super().send(*message, **more)
        self._busy = not self.begins_late

    async def commands(self) -> list[Command]:
        self.looks += 1
        return self.listed

    async def command(self, name: str, argument: str | None, block_id: str) -> None:
        """What is not listed is refused before it is drawn, and what is refused after that."""
        if name not in [command.name for command in self.listed]:
            raise RcError("not_found", f"/{name} is not a command this session offers")
        self.commands_run.append((name, argument, block_id))
        text = f"/{name} {argument}" if argument else f"/{name}"
        await self.channel.emit("user_message", block_id=block_id, text=text, source="remote")
        refusal = self.refuses.get(name)
        if refusal is not None:
            if self.says_why:
                await self.channel.error(refusal.message)
            raise refusal
        await self.goes_through.wait()
        if name == "review":
            self._busy = True
            await self.channel.begin_turn("remote")

    async def interrupt(self) -> bool:
        await super().interrupt()
        self._busy = self.goes_on
        return True


class Driven:
    """A hub with one idle session, and what it published."""

    def __init__(self, tmp_path: Path) -> None:
        self.hub: SessionHub
        self.hub, self.frames, self.registry = build_hub(tmp_path)
        self.info = AgentInfo("claude", True, capabilities=["commands", "queue_commands"])
        self.hub._agents = lambda: [self.info]
        self.entry = add_session(self.hub)
        self.agent = Agent(self.entry)
        self.entry.runner = self.agent

    async def send(self, text: str, mode: str = "auto", **more: Any) -> dict[str, Any]:
        params = {"session_id": "sess-1", "id": f"id of {text}", "text": text, "mode": mode}
        return await self.hub.send({**params, **more})

    async def works(self) -> None:
        """The agent is at work on a message."""
        assert await self.send("first") == {"accepted": "sent"}

    async def finish(self) -> None:
        await self.agent.finish()
        await drain(self.hub, self.entry)

    def ran(self) -> list[tuple[str, str | None]]:
        return [(name, argument) for name, argument, _ in self.agent.commands_run]

    def waiting(self) -> list[str]:
        return [str(item["text"]) for item in self.entry.queue]

    def events(self, *kinds: str) -> list[dict[str, Any]]:
        events = [frame["event"] for frame in self.frames if frame.get("type") == "session.event"]
        return [event for event in events if event["kind"] in kinds]

    def rows(self) -> list[tuple[str, str]]:
        """The bubbles of commands and the errors, in the order an app draws them."""
        events = self.events("user_message", "error")
        return [(event["kind"], event.get("text") or event["message"]) for event in events]


@pytest.fixture
def driven(tmp_path: Path) -> Any:
    built = Driven(tmp_path)
    yield built
    built.registry.close()


# ---------------------------------------------------------------- an idle agent


async def test_a_line_runs_the_command_at_once(driven: Driven) -> None:
    assert await driven.send(COMPACT) == {"accepted": "sent"}
    assert driven.ran() == [("compact", "keep the plan")]
    assert (driven.agent.sent, driven.waiting()) == ([], [])


async def test_a_command_names_no_session(driven: Driven) -> None:
    await driven.send(COMPACT)
    assert driven.entry.session.title == ""
    await driven.send("Fix the tests")
    assert driven.entry.session.title == "Fix the tests"


async def test_a_command_runs_by_its_own_name(driven: Driven) -> None:
    await driven.send("/Check the last commit")
    assert driven.ran() == [("review", "the last commit")]


async def test_a_line_is_words_to_a_claude_that_has_not_told_its_commands(driven: Driven) -> None:
    """It reads the line itself, so a command is run all the same, and this one is none."""
    driven.agent.listed = [OURS]
    assert await driven.send("/tmp is full") == {"accepted": "sent"}
    assert (driven.agent.sent, driven.ran()) == (["/tmp is full"], [])


async def test_a_command_that_cannot_run_now_is_refused(driven: Driven) -> None:
    driven.agent.refuses["compact"] = RcError("agent_unavailable", "nothing to compact")
    with pytest.raises(RcError, match="nothing to compact"):
        await driven.send(COMPACT)
    assert driven.events("error") == []


async def test_a_command_to_be_queued_runs_at_once_when_nothing_is_in_its_way(
    driven: Driven,
) -> None:
    """It is answered before that: pi's `/compact` is through after minutes."""
    driven.agent.goes_through.clear()
    async with asyncio.timeout(2):
        queued = await driven.send(COMPACT, "queue", queue_ts=7)
    assert queued == {"accepted": "queued", "queued_id": f"id of {COMPACT}"}
    second = asyncio.create_task(driven.send("second"))
    driven.agent.goes_through.set()
    assert await second == {"accepted": "sent"}
    assert (driven.ran(), driven.waiting()) == ([("compact", "keep the plan")], [])
    assert driven.agent.sent == ["second"]


async def test_a_command_brings_an_archived_session_back(driven: Driven) -> None:
    driven.entry.session.archived = True
    await driven.send(COMPACT)
    assert driven.entry.session.archived is False


async def test_the_same_request_runs_its_command_once(driven: Driven) -> None:
    both = await asyncio.gather(driven.send(COMPACT), driven.send(COMPACT))
    assert [*both, await driven.send(COMPACT)] == [{"accepted": "sent"}] * 3
    assert driven.ran() == [("compact", "keep the plan")]


# --------------------------------------------------------------- what is no line


@pytest.mark.parametrize("text", ["Run /compact", "/usr/bin/env is missing"])
async def test_words_cost_no_look_at_the_list(driven: Driven, text: str) -> None:
    """The look can start an agent's CLI."""
    await driven.send(text)
    assert (driven.agent.sent, driven.agent.looks) == ([text], 0)


async def test_a_name_the_session_does_not_offer_is_words(driven: Driven) -> None:
    await driven.send("/deploy now")
    assert (driven.agent.sent, driven.ran()) == (["/deploy now"], [])


async def test_a_line_with_files_is_a_message(driven: Driven) -> None:
    shot = {"name": "shot.png", "mime": "image/png", "data_base64": "aGk="}
    await driven.send(COMPACT, attachments=[shot])
    assert (driven.agent.sent, driven.ran()) == ([COMPACT], [])


async def test_an_agent_without_commands_gets_the_words(driven: Driven) -> None:
    driven.info.capabilities.clear()
    await driven.send(COMPACT)
    await driven.send("/status")
    assert driven.agent.sent == [COMPACT]
    assert driven.agent.steered == ["/status"]


async def test_the_resume_prompt_is_never_read_as_a_line(driven: Driven) -> None:
    await driven.hub.send({"session_id": "sess-1", "text": COMPACT}, source="resume")
    assert (driven.agent.sent, driven.ran()) == ([COMPACT], [])


# ------------------------------------------------------------- an agent at work


@pytest.mark.parametrize("mode", ["auto", "queue"])
async def test_a_command_waits_its_turn_and_is_never_steered(driven: Driven, mode: str) -> None:
    await driven.works()
    queued = await driven.send(COMPACT, mode)
    assert queued == {"accepted": "queued", "queued_id": f"id of {COMPACT}"}
    [entry] = driven.events("queue")[-1]["pending"]
    assert (entry["id"], entry["text"]) == (driven.entry.queue[0]["id"], COMPACT)
    assert set(entry) == {"id", "text", "ts"}
    assert (driven.ran(), driven.agent.steered) == ([], [])

    await driven.finish()
    assert (driven.ran(), driven.waiting()) == ([("compact", "keep the plan")], [])
    assert (driven.agent.sent, driven.events("queue")[-1]["pending"]) == (["first"], [])


async def test_a_queue_with_a_command_is_what_the_contract_shows(driven: Driven) -> None:
    await driven.works()
    frame = load_fixture("app/session.send.command.json")
    await driven.hub.send({**frame, "session_id": "sess-1"})
    published = driven.events("queue")[-1]
    [_, shown] = load_fixture("events/queue.command.json")["pending"]
    assert published["pending"] == [{**shown, "ts": published["pending"][0]["ts"]}]
    validator = event_validator()
    if validator is not None:
        validator.validate(published)
    await driven.finish()
    [bubble] = driven.events("user_message")
    assert (bubble["block_id"], bubble["text"]) == (frame["id"], "/compact keep the plan")


async def test_an_interrupt_stops_the_turn_and_runs_the_command(driven: Driven) -> None:
    """Next, whatever else waits, and answered before it is through."""
    await driven.works()
    await driven.send("later", "queue")
    driven.agent.goes_through.clear()
    async with asyncio.timeout(2):
        queued = await driven.send(COMPACT, "interrupt")
    assert queued == {"accepted": "queued", "queued_id": f"id of {COMPACT}"}
    driven.agent.goes_through.set()
    await drained(driven.entry)
    assert (driven.agent.interrupts, driven.ran()) == (1, [("compact", "keep the plan")])
    assert (driven.agent.sent, driven.waiting()) == (["first", "later"], [])


async def test_an_interrupt_with_nothing_to_stop_runs_the_command_at_once(driven: Driven) -> None:
    assert await driven.send(COMPACT, "interrupt") == {"accepted": "sent"}
    assert (driven.agent.interrupts, driven.ran()) == (0, [("compact", "keep the plan")])


async def test_an_interrupt_holds_the_command_when_the_agent_goes_on(driven: Driven) -> None:
    driven.agent.goes_on = True
    await driven.works()
    await driven.send("later", "queue")
    assert (await driven.send(COMPACT, "interrupt"))["accepted"] == "queued"
    assert driven.waiting() == [COMPACT, "later"]
    assert (driven.ran(), driven.agent.steered) == ([], [])


@pytest.mark.parametrize("mode", ["auto", "queue", "interrupt"])
async def test_what_is_known_not_to_run_is_refused_and_not_held(driven: Driven, mode: str) -> None:
    await driven.works()
    with pytest.raises(RcError) as caught:
        await driven.send("/context of the last turn", mode)
    assert (caught.value.code, driven.waiting()) == ("bad_request", [])
    assert driven.agent.interrupts == 0


# --------------------------------------------------------- when its turn comes


async def test_the_queue_goes_on_behind_a_command_that_begins_no_turn(driven: Driven) -> None:
    """Nothing will say that such a command is over."""
    await driven.works()
    for text in (COMPACT, "/context", "second", "third"):
        await driven.send(text, "queue")
    await driven.finish()
    assert driven.ran() == [("compact", "keep the plan"), ("context", None)]
    assert (driven.agent.sent, driven.waiting()) == (["first", "second"], ["third"])


async def test_what_stands_behind_a_command_with_a_turn_waits_for_its_end(driven: Driven) -> None:
    await driven.works()
    await driven.send("/review", "queue")
    await driven.send("second", "queue")
    await driven.finish()
    assert (driven.ran(), driven.waiting()) == ([("review", None)], ["second"])
    assert driven.agent.sent == ["first"]
    await driven.finish()
    assert (driven.agent.sent, driven.waiting()) == (["first", "second"], [])


async def test_one_message_goes_out_at_a_time(driven: Driven) -> None:
    """pi in a terminal says a moment after it took a message that its turn has begun."""
    await driven.works()
    for text in (COMPACT, "second", "third"):
        await driven.send(text, "queue")
    driven.agent.begins_late = True
    await driven.finish()
    assert (driven.agent.sent, driven.waiting()) == (["first", "second"], ["third"])


async def test_a_message_sent_now_goes_behind_the_command_before_it(driven: Driven) -> None:
    """The turn's end drains from a task of its own, and a message can come before that."""
    await driven.works()
    await driven.send(COMPACT, "queue")
    await driven.agent.finish()
    assert await driven.send("second") == {"accepted": "sent"}
    assert (driven.ran(), driven.agent.sent) == (
        [("compact", "keep the plan")],
        ["first", "second"],
    )


async def test_a_command_no_longer_offered_is_drawn_with_the_reason(driven: Driven) -> None:
    await driven.works()
    await driven.send("/CHECK  the last commit", "queue")
    await driven.send("second", "queue")
    driven.agent.listed = driven.agent.listed[:1]
    await driven.finish()
    why = "/review is not a command this session offers"
    assert driven.rows() == [("user_message", "/review the last commit"), ("error", why)]
    [bubble, reason] = driven.events("user_message", "error")
    assert (bubble["source"], reason["code"]) == ("remote", "not_found")
    assert (driven.agent.sent, driven.waiting()) == (["first", "second"], [])


async def test_one_the_agent_refuses_has_the_reason_below_it_once(driven: Driven) -> None:
    driven.agent.refuses["compact"] = RcError("bad_request", "nothing to compact")
    await driven.works()
    await driven.send(COMPACT, "queue")
    await driven.finish()
    assert driven.rows() == [("user_message", COMPACT), ("error", "nothing to compact")]


async def test_an_agent_that_says_why_itself_is_not_repeated(driven: Driven) -> None:
    """pi's runner does."""
    driven.agent.refuses["compact"] = RcError("agent_unavailable", "nothing to compact")
    driven.agent.says_why = True
    await driven.works()
    await driven.send(COMPACT, "queue")
    await driven.finish()
    assert driven.rows() == [("user_message", COMPACT), ("error", "nothing to compact")]


# ------------------------------------------------------- removed, and edited


async def test_a_command_is_removed_from_the_queue_as_a_message_is(driven: Driven) -> None:
    await driven.works()
    await driven.send(COMPACT, "queue")
    await driven.hub.queue_remove({"session_id": "sess-1", "queued_id": f"id of {COMPACT}"})
    await driven.finish()
    assert (driven.ran(), driven.events("queue")[-1]["pending"]) == ([], [])


@pytest.mark.parametrize(
    ("before", "after", "sent", "ran"),
    [
        ("compact it", COMPACT, ["first", "last"], [("compact", "keep the plan")]),
        (COMPACT, "compact it", ["first", "compact it"], []),
        (COMPACT, "/compact", ["first", "last"], [("compact", None)]),
    ],
)
async def test_an_edit_may_make_it_a_command_or_a_message(
    driven: Driven, before: str, after: str, sent: list[str], ran: list[tuple[str, str | None]]
) -> None:
    await driven.works()
    await driven.send(before, "queue")
    await driven.send("last", "queue")
    ts = driven.entry.queue[0]["ts"]
    await driven.hub.queue_remove({"session_id": "sess-1", "queued_id": f"id of {before}"})
    await driven.send(after, "queue", queue_ts=ts)
    assert driven.waiting() == [after, "last"]
    await driven.finish()
    assert (driven.agent.sent, driven.ran()) == (sent, ran)


# ------------------------------------------------- one that needs no turn (A82)


@pytest.mark.parametrize("mode", ["auto", "queue", "interrupt"])
async def test_one_that_only_looks_is_answered_during_a_turn(driven: Driven, mode: str) -> None:
    await driven.works()
    assert await driven.send("/Status", mode, queue_ts=1) == {"accepted": "sent"}
    [report] = driven.events("tool_call")
    assert (report["title"], report["status"]) == ("/status", "succeeded")
    assert (driven.waiting(), driven.agent.interrupts, driven.agent.steered) == ([], 0, [])
    assert await driven.send("/Status", mode, queue_ts=1) == {"accepted": "sent"}
    assert len(driven.events("tool_call")) == 1


async def test_one_that_only_looks_needs_no_terminal_s_leave(driven: Driven) -> None:
    driven.entry.session.control = "terminal"
    assert await driven.send("/skills") == {"accepted": "sent"}


async def test_words_behind_one_that_only_looks_are_refused(driven: Driven) -> None:
    await driven.works()
    with pytest.raises(RcError) as caught:
        await driven.send("/status of the build")
    assert caught.value.code == "bad_request"


async def test_an_agent_s_own_command_of_the_name_waits_its_turn(driven: Driven) -> None:
    """A skill called `status`, which the agent runs in a turn."""
    driven.agent.listed.append(Command("status", "The team's status", argument="arguments"))
    await driven.works()
    assert (await driven.send("/status of the build"))["accepted"] == "queued"
    await driven.finish()
    assert driven.ran() == [("status", "of the build")]


async def test_only_what_looks_leaves_a_scheduled_resume_alone(
    driven: Driven, monkeypatch: pytest.MonkeyPatch
) -> None:
    cancelled: list[str] = []

    async def cancel(session_id: str) -> None:
        cancelled.append(session_id)

    monkeypatch.setattr(driven.hub.resumes, "cancelled_by_person", cancel)
    await driven.send("/status")
    assert cancelled == []
    await driven.send(COMPACT)
    assert cancelled == ["sess-1"]


# ------------------------------------------------- a session a terminal holds


async def test_a_terminal_s_session_takes_an_edited_entry_alone(
    driven: Driven, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def listed(agent: str, spec: Any) -> list[Command]:
        return driven.agent.listed

    monkeypatch.setattr(hub_module, "offline_commands", listed)
    entry, session = driven.entry, driven.entry.session
    entry.runner, session.control, session.held = None, "terminal", True
    with pytest.raises(RcError) as caught:
        await driven.send(COMPACT, "queue")
    assert caught.value.code == "conflict"
    assert (await driven.send(COMPACT, "queue", queue_ts=7))["accepted"] == "queued"

    entry.runner, session.control = driven.agent, "remote"
    await drain(driven.hub, entry)
    assert (driven.ran(), driven.agent.sent) == ([("compact", "keep the plan")], [])
