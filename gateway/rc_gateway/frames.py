"""Frame vocabulary the gateway understands.

The gateway parses only what it routes: the envelope (``type``, ``id``), the addressing fields
(``device_id``, ``session_id``), ``seq`` on events and the ``Session`` summaries it indexes.
Everything else is forwarded byte-for-byte as it arrived. Unknown fields are preserved, never
rejected (protocol preamble).
"""

from __future__ import annotations

from typing import Any

#: Every ``hello`` carries this; a mismatch is a hard error.
PROTOCOL_VERSION = 1
REQUEST_TIMEOUT_SECONDS = 60.0
PING_INTERVAL_SECONDS = 25.0
SILENT_TIMEOUT_SECONDS = 90.0
MAX_EVENT_BYTES = 64 * 1024
DELTA_FLUSH_MS = 80

#: Largest WebSocket text message the gateway will read. Session events are capped at 64 KiB
#: (§4), but a ``session.send`` may carry 8 attachments of 6 MiB each (§5); base64 inflates that
#: to roughly 64 MiB, so the read limit has to clear it or a legal frame would kill the socket.
MAX_ATTACHMENTS = 8
MAX_ATTACHMENT_BYTES = 6 * 1024 * 1024
WS_MAX_MESSAGE_BYTES = 72 * 1024 * 1024
#: A78: files a message may have when they went up ahead of it, which it then only names.
MAX_FILES = 100
#: A78: one piece of a file on its way to a device. The file itself has no bound.
UPLOAD_PIECE_BYTES = 512 * 1024
UPLOAD_PIECE_CHARS = (UPLOAD_PIECE_BYTES + 2) // 3 * 4

Frame = dict[str, Any]

#: With `archived: true` it closes a session the device drives (A39); the gateway watches for one.
SESSION_ARCHIVE = "session.archive"
#: A page of a session's stored events, which the gateway logs the size and time of (A60).
SESSION_HISTORY = "session.history"
#: An older session of an agent, brought into the list (A81). It names the device as well, since the
#: gateway need not know the session yet.
SESSION_OPEN = "session.open"

#: App requests the gateway forwards to a device, mapped to the field that names the target.
FORWARDED_BY_SESSION = frozenset(
    {
        "session.send",
        "session.stop",
        "session.approve",
        "session.answer",
        "session.set",
        SESSION_HISTORY,
        "session.block",
        # A77: a file of the computer, read when the person presses its name. The gateway passes it
        # on to the one connection that asked, as every reply, and keeps nothing of it.
        "session.file",
        "session.commands",
        "session.command",
        "session.queue_remove",
        # A35: the device owns the schedule, so both of these are questions only it can answer.
        "session.resume_set",
        "session.resume_cancel",
        "session.takeover",
        SESSION_ARCHIVE,
        "session.delete",
    }
)
#: Forwarded requests whose reply carries the device's `Session` as `result.session` (§6.3), which
#: the gateway marks as it marks every session an app receives (A47).
SESSION_RESULT_TYPES = frozenset(
    {
        "session.create",
        SESSION_OPEN,
        "session.set",
        "session.resume_set",
        "session.resume_cancel",
        "session.takeover",
        SESSION_ARCHIVE,
    }
)
#: A62: the task board's two requests, which the gateway answers itself, and the frame it pushes.
BOARD_GET = "board.get"
BOARD_REFRESH = "board.refresh"
BOARD_UPDATED = "board.updated"
BOARD_REQUESTS = frozenset({BOARD_GET, BOARD_REFRESH})
#: A83: what the person may want to answer now, which the gateway answers itself too.
SUGGESTION_GET = "suggestion.get"
#: A38: a terminal belongs to a machine, never to a session, so all five name the device.
#: ``terminal.detach`` is deliberately absent: only the gateway sends it, on its own account.
TERMINAL_OPEN = "terminal.open"
TERMINAL_INPUT = "terminal.input"
TERMINAL_RESIZE = "terminal.resize"
TERMINAL_ATTACH = "terminal.attach"
TERMINAL_CLOSE = "terminal.close"
TERMINAL_DETACH = "terminal.detach"
TERMINAL_OUTPUT = "terminal.output"
TERMINAL_EXITED = "terminal.exited"

#: A78: a file goes to the device in pieces, ahead of the message that names it. The gateway passes
#: each piece on and keeps nothing of it.
DEVICE_UPLOAD = "device.upload"

FORWARDED_BY_DEVICE = frozenset(
    {
        "session.create",
        SESSION_OPEN,
        # A81: a page of all the sessions an agent has on the computer, for the one who asked. The
        # gateway keeps nothing of it and writes nothing of it to a log.
        "device.sessions",
        "device.dirs",
        "device.mkdir",
        "device.git",
        "device.agents",
        "device.update",
        DEVICE_UPLOAD,
        "device.upload_cancel",
        TERMINAL_OPEN,
        TERMINAL_INPUT,
        TERMINAL_RESIZE,
        TERMINAL_ATTACH,
        TERMINAL_CLOSE,
    }
)
FORWARDED_TYPES = FORWARDED_BY_SESSION | FORWARDED_BY_DEVICE
#: A86: the requests that start work on a device. The gateway holds them while the device is asked
#: to update and while it does, because the restart that follows would cut short what they start.
STARTS_WORK = frozenset(
    {"session.create", "session.send", "session.command", "session.takeover", TERMINAL_OPEN}
)
#: Of those, the ones that are refused rather than sent on late: they would act after the app has
#: told the person that they failed. A message only turns up late, and a copy of it sent again is
#: known by its id.
BRIEFLY_HELD = frozenset({"session.command", "session.takeover", TERMINAL_OPEN})

#: A38: the two frames a device pushes for a terminal. Both name one app connection in ``to``,
#: and the gateway delivers them to that connection alone (§7.3).
TERMINAL_PUSH_TYPES = frozenset({TERMINAL_OUTPUT, TERMINAL_EXITED})

#: A22: an accepted reply to this puts the device into `updating` until it comes back.
DEVICE_UPDATE = "device.update"
DEVICE_UPDATE_FAILED = "update.failed"
#: A86: a device that refused the gateway's own request because it was in use says that it is free.
DEVICE_UPDATE_READY = "update.ready"

#: Frames a device may send unsolicited.
DEVICE_PUSH_TYPES = (
    frozenset(
        {
            "session.updated",
            "session.removed",
            "session.event",
            "agents.updated",
            DEVICE_UPDATE_FAILED,
            DEVICE_UPDATE_READY,
        }
    )
    | TERMINAL_PUSH_TYPES
)

#: Amendment A4 close codes. 4401 tells an app to stop reconnecting and return to login; 4403
#: means the credential is real but not allowed here; 4001 means a newer device connection took
#: this device's slot; 1008 is reserved for protocol violations. Anything else means "reconnect
#: with backoff".
CLOSE_UNAUTHORIZED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_DEVICE_REPLACED = 4001
CLOSE_PROTOCOL_ERROR = 1008
CLOSE_SLOW_CLIENT = 4008
#: This account already holds as many `/ws/app` sockets as the gateway allows, so its oldest was
#: closed. Deliberately outside the A4 table: §2.4 gives every other code the meaning "reconnect
#: with backoff", which is exactly right here, so this needs no amendment.
CLOSE_TOO_MANY_APPS = 4009

#: The full §1 error vocabulary lives here even where the gateway does not raise a code itself, so
#: every component reads one list rather than three partial ones.
ERROR_BAD_REQUEST = "bad_request"
ERROR_UNAUTHORIZED = "unauthorized"
ERROR_FORBIDDEN = "forbidden"
ERROR_NOT_FOUND = "not_found"
ERROR_DEVICE_OFFLINE = "device_offline"
ERROR_AGENT_UNAVAILABLE = "agent_unavailable"
ERROR_CONFLICT = "conflict"
ERROR_TIMEOUT = "timeout"
ERROR_INTERNAL = "internal"
ERROR_UNSUPPORTED = "unsupported"
ERROR_TOO_LARGE = "too_large"


def ok_reply(request_id: str, result: Frame) -> Frame:
    return {"type": "reply", "id": request_id, "ok": True, "result": result}


def error_reply(request_id: str, code: str, message: str) -> Frame:
    return {
        "type": "reply",
        "id": request_id,
        "ok": False,
        "error": {"code": code, "message": message},
    }


def frame_type(frame: Frame) -> str:
    value = frame.get("type")
    return value if isinstance(value, str) else ""


def request_id(frame: Frame) -> str:
    value = frame.get("id")
    return value if isinstance(value, str) and value else ""


def text_field(frame: Frame, name: str) -> str:
    value = frame.get(name)
    return value if isinstance(value, str) else ""


def int_field(frame: Frame, name: str) -> int | None:
    value = frame.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def bool_field(frame: Frame, name: str) -> bool | None:
    """A boolean a frame may omit. ``None`` means the peer said nothing, which is not ``False``.

    A38 turns on this distinction: a device older than the amendment reports no ``terminal`` at
    all, and the `Device` object leaves the field out rather than claiming the shell is off.
    """
    value = frame.get(name)
    return value if isinstance(value, bool) else None


def object_field(frame: Frame, name: str) -> Frame | None:
    value = frame.get(name)
    return value if isinstance(value, dict) else None
