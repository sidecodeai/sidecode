"""The prompts a Claude Code of the device's was handed, until it says that it took them (A84).

It reads its input as it comes and takes a prompt when it can: right away, after the tool calls of a
running turn, or as the next turn. Started with `NAMES_PROMPTS`, it then sends the prompt back as a
`user` row with the uuid it was written with: once, and before the result of the turn that deals
with it. Measured with 2.1.291 and 2.1.358, which name some otherwise, late or not at all:

- A command is named once it is through, and one that a terminal alone has (`/help`) never.
- A prompt that is stopped while a `UserPromptSubmit` hook of the person looks at it may not be.
- One that such a hook refuses is named by its words, in a line of the CLI's own.

Several that wait for the end of a turn become one prompt, for the hook as well. All but the last of
them are named before the turn that answers them begins, and the last one in it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from ...attachments import Attachment

# What the CLI is started with, as the SDK's `extra_args`.
NAMES_PROMPTS: dict[str, str | None] = {"replay-user-messages": None}
# What the words of a refused prompt stand behind, at the end of the line that says why.
_ORIGINAL = "\n\nOriginal prompt: "
# How long the CLI has to drop the prompts it is asked to, and to answer a Stop. The SDK would wait
# a minute for the answer, of one that was closed meanwhile as well, and for ever to write to a CLI
# that reads nothing any more.
RECALL_TIMEOUT = 2.0
STOP_TIMEOUT = 15.0


@dataclass(slots=True, eq=False)
class Prompt:
    """One message, as Claude Code is handed it."""

    # The person's words, and where their files are.
    text: str
    files: list[Attachment]
    # The `user_message` it still owes the conversation; None once that is out.
    bubble: dict[str, Any] | None
    # Whether the open turn is to answer it, and so cannot end before it was taken.
    awaited: bool = False
    # Whether the CLI may be at it, though it has not named it: it has begun a turn since this was
    # written, or has not said that it dropped it when it was asked to.
    begun: bool = False
    # Whether it has said so. Asked again, it does not know the prompt any more.
    dropped: bool = False
    uuid: str = field(default_factory=lambda: str(uuid4()))

    async def row(self) -> AsyncIterator[dict[str, Any]]:
        """What the CLI reads, in the shape the SDK's `query` takes a prompt with a uuid in."""
        yield {
            "type": "user",
            "message": {"role": "user", "content": self.text},
            "parent_tool_use_id": None,
            "uuid": self.uuid,
        }


def _requests(client: Any) -> Callable[..., Awaitable[dict[str, Any]]] | None:
    """How the CLI is asked what the SDK has no method for: by the client's private query object,
    as for a rename (A55)."""
    send: Callable[..., Awaitable[dict[str, Any]]] | None = getattr(
        getattr(client, "_query", None), "_send_control_request", None
    )
    return send


class Written:
    """The prompts that wait to be taken, the oldest first."""

    def __init__(self) -> None:
        self._waiting: list[Prompt] = []
        # Whether the turn the CLI is at has named a prompt of ours since it began.
        self._named = False

    def __bool__(self) -> bool:
        return bool(self._waiting)

    def __iter__(self) -> Iterator[Prompt]:
        """Those that wait now; whoever goes through them can take them back."""
        return iter(tuple(self._waiting))

    @property
    def awaited(self) -> bool:
        """Whether one waits that the open turn is to answer."""
        return any(prompt.awaited for prompt in self._waiting)

    def add(self, prompt: Prompt) -> None:
        self._waiting.append(prompt)

    def take_back(self, prompt: Prompt) -> bool:
        """Forget a prompt that the CLI will not take; False where it does not wait any more."""
        if prompt not in self._waiting:
            return False
        self._waiting.remove(prompt)
        return True

    async def recall(self, client: Any) -> bool:
        """Have the CLI drop them all, and say whether it has dropped every one.

        One that is stopped, or told to end, would go on with them. It keeps those that it has
        begun with, and one that is slow to answer can be at them as well.
        """
        send = _requests(client)
        if send is None:
            return False
        asked = tuple(self._waiting)
        requests = [
            {"subtype": "cancel_async_message", "message_uuid": prompt.uuid} for prompt in asked
        ]
        answers = await asyncio.gather(
            *(asyncio.wait_for(send(request), RECALL_TIMEOUT) for request in requests),
            return_exceptions=True,
        )
        for prompt, answer in zip(asked, answers, strict=True):
            if isinstance(answer, dict) and answer.get("cancelled"):
                prompt.dropped = True
            prompt.begun = not prompt.dropped
        return all(prompt.dropped for prompt in asked)

    async def interrupt(self, client: Any) -> bool:
        """Have the CLI stop what it is at, and say whether all of them wait on.

        Its answer names those that do. The SDK's own method keeps that to itself.
        """
        send, waiting = _requests(client), tuple(self._waiting)
        async with asyncio.timeout(STOP_TIMEOUT):
            if send is None:
                await client.interrupt()
                return False
            queued = (await send({"subtype": "interrupt"})).get("still_queued")
        return isinstance(queued, list) and all(prompt.uuid in queued for prompt in waiting)

    def await_all(self) -> None:
        """A turn opens, which is to answer all that wait."""
        for prompt in self._waiting:
            prompt.awaited = True

    def turn_begins(self) -> None:
        """The CLI begins a turn, for one of them or by itself."""
        self._named = False
        for prompt in self._waiting:
            prompt.begun = not prompt.dropped

    def claim(self, name: str | None) -> Prompt | None:
        """The prompt a row of the CLI's names, or None for a row that is no prompt of ours."""
        prompt = next((prompt for prompt in self._waiting if prompt.uuid == name), None)
        return self._taken(prompt)

    def refused(self, line: str) -> tuple[Prompt, str] | None:
        """The prompt a hook of the person's refused, by the CLI's line about it, and the reason."""
        reason, original, _ = line.partition(_ORIGINAL)
        if not original:
            return None
        # It may be the last of several that became one, so the line ends with its words. Where it
        # ends with those of more than one, the longest tell the most.
        ends = [
            prompt
            for prompt in self._waiting
            if line.endswith((f"{_ORIGINAL}{prompt.text}", f"\n{prompt.text}"))
        ]
        prompt = self._taken(max(ends, key=lambda prompt: len(prompt.text), default=None))
        return None if prompt is None else (prompt, reason)

    def passed_over(self) -> Prompt | None:
        """The prompt a turn of the CLI's was for, where that turn is over and has named none."""
        if self._named:
            return None
        return self._taken(next((prompt for prompt in self._waiting if prompt.begun), None))

    def _taken(self, prompt: Prompt | None) -> Prompt | None:
        if prompt is not None:
            self._waiting.remove(prompt)
            self._named = True
        return prompt
