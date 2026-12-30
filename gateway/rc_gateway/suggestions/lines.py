"""What the model reads of one event (A83): no more than the permission page says is sent.

The page names the person's messages, the agent's replies, the names of the tools it ran and its
errors (PROTOCOL 8.1, U3 and U4). Everything else the task board's model reads is left out here:
a tool's title, which for a shell is its command and whatever secret stands in it, what the agent
asked to be allowed, the questions it put, its plan, how a turn ended, and what other agents and
background tasks wrote into the conversation. An event of a kind nobody thought of is left out too.
"""

from __future__ import annotations

import re

from ..board.window import Event, Quote, board_line, is_person_message, status_word

#: What is told as the task board tells it.
_AS_ON_THE_BOARD = frozenset({"assistant_text", "error"})
#: A tool's name: one word. An agent that names none leaves a title in its place, which may be the
#: command, and then the tool is told by its kind.
_NAME = re.compile(r"[A-Za-z][\w.:-]{0,63}", re.ASCII)


def told(event: Event, *, said: Quote, plan: bool) -> str | None:
    if event.get("kind") == "tool_call":
        return f"TOOL {status_word(event.get('status'))}: {_tool(event)}"
    if is_person_message(event) or event.get("kind") in _AS_ON_THE_BOARD:
        return board_line(event, said=said, plan=plan)
    return None


def _tool(event: Event) -> str:
    name = event.get("tool")
    if isinstance(name, str) and _NAME.fullmatch(name):
        return name
    return status_word(event.get("tool_kind"))
