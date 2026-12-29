"""A session's conversation and open requests, read from a brief ``session.history`` page (A71).

Everything here was written by the coding agent, by the tools it ran or by whoever typed into the
session, so it all goes to the client under ``untrusted``: cleaned of control characters, each item
cut to a bound, never tool input or output.
"""

from __future__ import annotations

from typing import Any

from .text import block, iso, line

Event = dict[str, Any]

MESSAGE_CHARS = 2000
TOOL_CHARS = 300
PROMPT_CHARS = 2000
PLAN_CHARS = 4000
OPTION_CHARS = 200
MAX_OPTIONS = 20
MAX_QUESTIONS = 10


def blocks(events: list[Event]) -> list[Event]:
    """The newest state of each block, in display order (``first_seq ?? seq``)."""
    latest: dict[str, Event] = {}
    for event in events:
        key = str(event.get("block_id") or f"seq-{event.get('seq')}")
        latest[key] = event
    return sorted(latest.values(), key=_order)


def conversation(events: list[Event], count: int) -> list[Event]:
    """The last ``count`` user, agent and tool items."""
    items: list[Event] = []
    for event in blocks(events):
        item = _item(event)
        # A computer that has not been updated sends the words of a failure twice, as the reply and
        # as the error, and the history of one that has been keeps them so.
        if item is None or (event.get("kind") == "error" and items and _alike(item, items[-1])):
            continue
        items.append(item)
    return items[-count:]


def pending(events: list[Event]) -> list[Event]:
    """The approvals and questions still waiting on the person."""
    found: list[Event] = []
    for event in blocks(events):
        if event.get("status") != "pending":
            continue
        if event.get("kind") == "approval":
            found.append(_approval(event))
        elif event.get("kind") == "question":
            found.append(_question(event))
    return found


def _item(event: Event) -> Event | None:
    kind = event.get("kind")
    if kind == "user_message":
        role, text = "user", block(event.get("text"), MESSAGE_CHARS)
    elif kind == "assistant_text":
        role, text = "agent", block(event.get("text") or event.get("delta"), MESSAGE_CHARS)
    elif kind == "tool_call":
        role, text = "tool", _tool_line(event)
    elif kind == "error" and (said := block(event.get("message"), MESSAGE_CHARS)):
        # A client knows three roles, and what a failed turn says of itself is the agent's to say.
        role, text = "agent", said
    else:
        return None
    return {"role": role, "text": text, "time": iso(event.get("ts"))}


def _alike(item: Event, other: Event) -> bool:
    return bool(item["role"] == other["role"] and item["text"] == other["text"])


def _tool_line(event: Event) -> str:
    status = line(event.get("status"), 20)
    title = line(event.get("title") or event.get("tool"), TOOL_CHARS)
    return line(f"{line(event.get('tool'), 60)}: {title} ({status})", TOOL_CHARS)


def _approval(event: Event) -> Event:
    text = line(event.get("title") or event.get("tool"), PROMPT_CHARS)
    plan = event.get("input", {}).get("plan") if isinstance(event.get("input"), dict) else None
    if event.get("approval_kind") == "plan" and plan:
        text = f"{text}\n\n{block(plan, PLAN_CHARS)}"
    return {
        "request_id": event.get("request_id"),
        "kind": "approval",
        "text": text,
        "tool": line(event.get("tool"), 60),
        "options": _options(event.get("options")),
    }


def _question(event: Event) -> Event:
    questions = [
        {
            "id": item.get("id"),
            "prompt": block(item.get("prompt"), PROMPT_CHARS),
            "options": _options(item.get("options")),
            "multi": item.get("multi") is True,
            "allow_text": item.get("allow_text") is True,
        }
        for item in (event.get("questions") or [])[:MAX_QUESTIONS]
        if isinstance(item, dict)
    ]
    return {
        "request_id": event.get("request_id"),
        "kind": "question",
        "text": "\n".join(str(item["prompt"]) for item in questions),
        "questions": questions,
    }


def _options(options: object) -> list[Event]:
    if not isinstance(options, list):
        return []
    found: list[Event] = []
    for option in options[:MAX_OPTIONS]:
        if not isinstance(option, dict) or not isinstance(option.get("id"), str):
            continue
        entry: Event = {"id": option["id"], "label": line(option.get("label"), OPTION_CHARS)}
        if option.get("description"):
            entry["description"] = line(option.get("description"), OPTION_CHARS)
        found.append(entry)
    return found


def _order(event: Event) -> int:
    for name in ("first_seq", "seq"):
        value = event.get(name)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return 0
