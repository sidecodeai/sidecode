"""The tools that act: start, send, answer, approve and stop (A71).

What reaches a coding agent (a new session's first message, a message, an answer, an approval's
message) needs the grant's consent version; the connection page is where the person gave it.
"""

from __future__ import annotations

from typing import Any

from ..context import Caller
from ..limits import CONSENT_VERSION
from . import args as read
from . import errors
from .account import Account
from .errors import ToolFailure
from .text import line
from .views import TITLE_CHARS, offered

Frame = dict[str, Any]

#: `session.send` text, §2.6.
MESSAGE_BYTES = 64 * 1024
#: A plan card's message, §5.7.
APPROVAL_MESSAGE_CHARS = 4000
MAX_ANSWER_CHARS = 16 * 1024
SEND_MODES = ("auto", "queue", "interrupt")


def require_consent(caller: Caller) -> None:
    if caller.consent_version != CONSENT_VERSION:
        raise ToolFailure(errors.CONSENT)


async def start_session(account: Account, caller: Caller, args: Frame) -> Frame:
    require_consent(caller)
    record = await account.computer(args.get("computer_id"))
    agent_id = read.required_text(args, "agent", max_chars=64)
    agent = next(
        (
            item
            for item in record.agents
            if isinstance(item, dict) and item.get("agent") == agent_id and item.get("available")
        ),
        None,
    )
    if agent is None:
        raise ToolFailure("That agent is not available on that computer.")
    request: Frame = {
        "type": "session.create",
        "device_id": record.device_id,
        "agent": agent_id,
        "cwd": read.required_text(args, "folder"),
        "first_message": read.message_text(args, "message", max_bytes=MESSAGE_BYTES),
    }
    title = read.optional_text(args, "title", max_chars=TITLE_CHARS)
    if title:
        request["title"] = title
    for name, catalogue in (
        ("model", "models"),
        ("permission_mode", "permission_modes"),
        ("effort", "efforts"),
    ):
        value = read.optional_text(args, name, max_chars=128)
        if value is None:
            continue
        if value not in offered(agent.get(catalogue)):
            label = name.replace("_", " ")
            raise ToolFailure(f"That {label} is not offered by this agent on that computer.")
        request[name] = value
    result = await account.request(request, not_found=errors.COMPUTER_NOT_FOUND)
    created = result.get("session")
    session: Frame = created if isinstance(created, dict) else {}
    return {
        "session_id": session.get("session_id"),
        "state": session.get("state"),
        "title": line(session.get("title"), TITLE_CHARS),
    }


async def send_message(account: Account, caller: Caller, args: Frame) -> Frame:
    require_consent(caller)
    summary = await account.session(args.get("session_id"))
    result = await account.request(
        {
            "type": "session.send",
            "session_id": summary["session_id"],
            "text": read.message_text(args, "text", max_bytes=MESSAGE_BYTES),
            "mode": read.choice(args, "mode", SEND_MODES, default="auto"),
        },
        not_found=errors.SESSION_NOT_FOUND,
    )
    answer: Frame = {"accepted": result.get("accepted", "sent")}
    if isinstance(result.get("queued_id"), str):
        answer["queued_id"] = result["queued_id"]
    return answer


async def answer_question(account: Account, caller: Caller, args: Frame) -> Frame:
    require_consent(caller)
    summary = await account.session(args.get("session_id"))
    await account.request(
        {
            "type": "session.answer",
            "session_id": summary["session_id"],
            "request_id": read.required_text(args, "request_id", max_chars=128),
            "answers": _answers(args.get("answers")),
        },
        not_found=errors.REQUEST_NOT_FOUND,
    )
    return {"answered": True}


async def respond_to_approval(account: Account, caller: Caller, args: Frame) -> Frame:
    summary = await account.session(args.get("session_id"))
    request: Frame = {
        "type": "session.approve",
        "session_id": summary["session_id"],
        "request_id": read.required_text(args, "request_id", max_chars=128),
        "option_id": read.required_text(args, "option_id", max_chars=128),
    }
    message = read.optional_text(args, "message", max_chars=APPROVAL_MESSAGE_CHARS)
    if message:
        require_consent(caller)
        request["message"] = message
    await account.request(request, not_found=errors.REQUEST_NOT_FOUND)
    return {"responded": True, "option_id": request["option_id"]}


async def stop_session(account: Account, caller: Caller, args: Frame) -> Frame:
    summary = await account.session(args.get("session_id"))
    await account.request(
        {"type": "session.stop", "session_id": summary["session_id"]},
        not_found=errors.SESSION_NOT_FOUND,
    )
    return {"stopped": True}


def _answers(value: object) -> dict[str, Any]:
    """Question id to a list of option ids, or to free text (§5.8)."""
    refusal = ToolFailure(
        "answers must map each question id to a list of option ids or to a text answer."
    )
    if not isinstance(value, dict) or not value:
        raise refusal
    total = 0
    for key, answer in value.items():
        if isinstance(answer, str):
            total += len(answer)
        elif not isinstance(answer, list) or not all(isinstance(item, str) for item in answer):
            raise refusal
        if not isinstance(key, str) or not key:
            raise refusal
    if total > MAX_ANSWER_CHARS:
        raise ToolFailure("answers are longer than 16 KiB.")
    return value
