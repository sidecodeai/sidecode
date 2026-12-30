"""An agent's older sessions, found and brought into the list (A81).

`device.sessions` reads a page of what an agent has on this computer, and `session.open` makes one
of them a session like the others: resumable, held by nobody, with its history. Neither starts the
agent. What was read of a session is what an app gets until something is written to it again: no
file is followed for one that is only looked at. A session somebody goes on with is the newest its
agent has, so the mirror's next scan finds it and reads on from the mark that was left here.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from typing import TYPE_CHECKING, Any

from ..agents.codex import item_mark
from ..agents.grok import cursor as grok_cursor
from ..agents.past import OpenedSession, PastQuery, PastSession, bad_cursor, folded
from ..agents.past_rows import TODOS
from ..agents.registry import PastSpec, open_past, past_sessions
from ..errors import RcError
from ..logging_setup import logger
from ..models import AgentInfo, Session, title_from_text
from . import offsets, titles
from .channel import todo_counts

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .hub import SessionEntry, SessionHub

log = logger("rc_client.past")

CAPABILITY = "past_sessions"
DEFAULT_LIMIT = 30
MAX_LIMIT = 50
MAX_QUERY = 200


class PastSessions:
    """Answers the two requests for the hub's device."""

    def __init__(self, hub: SessionHub) -> None:
        self.hub = hub
        # One session is opened at a time: two requests for the same one find the first's.
        self._turn = asyncio.Lock()
        self._opening: set[asyncio.Task[dict[str, Any]]] = set()

    # --------------------------------------------------------------- listing

    async def listing(self, params: dict[str, Any]) -> dict[str, Any]:
        """`device.sessions`: one page, the most recently used first."""
        info = self._agent(params)
        words, cwd = _words(params), _folder(params)
        asked = _digest(info.agent, words, cwd)
        query = PastQuery(
            limit=_limit(params),
            words=words,
            cwd=cwd,
            after=_position(params.get("cursor"), asked),
            names=self._names(info.agent),
        )
        page = await past_sessions(info.agent, self._spec(info), query)
        reply: dict[str, Any] = {
            "sessions": [self._to_dict(info.agent, found) for found in page.sessions]
        }
        if page.next is not None:
            reply["next"] = _cursor(page.next, asked)
        return reply

    def _agent(self, params: dict[str, Any]) -> AgentInfo:
        agent = params.get("agent")
        if not isinstance(agent, str) or not agent:
            raise RcError("bad_request", "agent is required")
        info = self.hub.agent_info(agent)
        if CAPABILITY not in info.capabilities:
            raise RcError("unsupported", f"the older {agent} sessions cannot be reached from here")
        if not info.available:
            raise RcError("agent_unavailable", f"{agent} is not installed on this device")
        return info

    def _spec(self, info: AgentInfo) -> PastSpec:
        return PastSpec(path=info.path, codex_daemon=self.hub.codex_daemon)

    def _names(self, agent: str) -> dict[str, str]:
        """The names persons gave to the agent's sessions, wherever they did (A55)."""
        return {
            session_id: entry.session.title
            for session_id, entry in self.hub.entries.items()
            if entry.session.agent == agent and titles.pinned(self.hub.registry, session_id)
        }

    def _to_dict(self, agent: str, found: PastSession) -> dict[str, Any]:
        entry = self.hub.entries.get(found.session_id)
        row: dict[str, Any] = {
            "session_id": found.session_id,
            "agent": agent,
            "cwd": found.cwd,
            "title": found.title or (entry.session.title if entry is not None else ""),
            "updated_at": found.updated_at,
            "listed": entry is not None,
        }
        if found.created_at is not None:
            row["created_at"] = found.created_at
        if found.branch:
            row["branch"] = found.branch
        if entry is not None and entry.session.archived:
            row["archived"] = True
        return row

    # --------------------------------------------------------------- opening

    async def open(self, params: dict[str, Any]) -> dict[str, Any]:
        """`session.open`: bring one session into the list, whole even when nobody waits for it."""
        info = self._agent(params)
        session_id = params.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            raise RcError("bad_request", "session_id is required")
        task = asyncio.create_task(self._open(info, session_id), name="open-past-session")
        self._opening.add(task)
        task.add_done_callback(self._opened)
        return await asyncio.shield(task)

    def _opened(self, task: asyncio.Task[dict[str, Any]]) -> None:
        self._opening.discard(task)
        if not task.cancelled():
            # Heard here as well, for one whose request was cancelled.
            task.exception()

    async def _open(self, info: AgentInfo, session_id: str) -> dict[str, Any]:
        async with self._turn:
            entry = self.hub.entries.get(session_id)
            if entry is not None and entry.session.agent != info.agent:
                raise _unknown(session_id)
            if entry is None:
                opened = await open_past(info.agent, self._spec(info), session_id)
                if opened is None:
                    raise _unknown(session_id)
                # A scan may have taken it on in the meantime.
                listed = self.hub.entries.get(session_id)
                entry = listed or self._register(info.agent, opened)
                try:
                    await self._fill(entry, opened)
                except BaseException:
                    if listed is None:
                        self.hub.take_back(entry)
                    raise
            elif self._is_blank(entry):
                await self._fill(entry, await self._history_of(info, entry))
            await self.hub.look_for_terminal(entry)
            # It is the person's now, so nothing withdraws it as another application's (A59).
            self.hub.note_app_request(session_id)
            if entry.session.archived:
                entry.session.archived = False
                if entry.session.state == "stopped":
                    entry.session.state = "idle"
            # Said before the reply: the gateway knows a session by this, and an app looks at once.
            await entry.channel.publish_summary(touch=False)
            return {"session": entry.session.to_dict()}

    def _is_blank(self, entry: SessionEntry) -> bool:
        """Whether a session is in the list without its history, and nobody is adding to it.

        An agent's own list names a session before the device has read a word of it.
        """
        unused = entry.runner is None and entry.session.control in ("none", "remote")
        return unused and not self.hub.registry.has_events(entry.session.session_id)

    async def _history_of(self, info: AgentInfo, entry: SessionEntry) -> OpenedSession | None:
        """What the agent has of a session in the list, which is there without it as well."""
        try:
            return await open_past(info.agent, self._spec(info), entry.session.session_id)
        except RcError as exc:
            log.warning(
                "the history of a listed session could not be read", error=exc.message[:120]
            )
            return None

    def _register(self, agent: str, opened: OpenedSession) -> SessionEntry:
        past, registry = opened.past, self.hub.registry
        # What an earlier life of it in the list left behind (`session.delete`) is not true now.
        titles.forget(registry, past.session_id)
        if past.named:
            titles.pin(registry, past.session_id)
        return self.hub.register_mirrored(
            Session(
                session_id=past.session_id,
                device_id=self.hub.device_id,
                agent=agent,
                cwd=past.cwd,
                title=title_from_text(past.title),
                state="idle",
                origin="terminal",
                control="none",
                model=opened.settings.get("model"),
                permission_mode=opened.settings.get("permission_mode"),
                effort=opened.settings.get("effort"),
                created_at=past.created_at or past.updated_at,
                updated_at=past.updated_at,
            ),
            transcript=opened.path,
        )

    async def _fill(self, entry: SessionEntry, opened: OpenedSession | None) -> None:
        """Store what was read, and mark how far that was for whoever reads on."""
        if opened is None or not self._is_blank(entry):
            return
        registry, session_id = self.hub.registry, entry.session.session_id
        marks = _marks(session_id, opened)
        before = {key: registry.get_kv(key) for key in marks}
        for key, mark in marks.items():
            registry.set_kv(key, mark)
        for event in opened.events:
            if event.kind == TODOS:
                entry.session.todos = todo_counts(event.fields["items"])
        try:
            await entry.channel.restore(opened.events)
        except BaseException:
            # A part of a history would pass for all of it the next time, and a mark for its end.
            registry.forget_events(session_id)
            for key, value in before.items():
                registry.put_back_kv(key, value)
            raise


def _marks(session_id: str, opened: OpenedSession) -> dict[str, str]:
    """How far the history goes, for each of those who read on from it, by the mark's key."""
    marks = {
        offsets.offset_key(session_id): opened.offset,
        grok_cursor.key(session_id): opened.cursor,
        item_mark.key(session_id): opened.last_item,
    }
    return {key: str(mark) for key, mark in marks.items() if mark is not None}


# ------------------------------------------------------------- the parameters


def _unknown(session_id: str) -> RcError:
    return RcError("not_found", f"unknown session {session_id[:80]}")


def _words(params: dict[str, Any]) -> tuple[str, ...]:
    query = params.get("query")
    if query is None:
        return ()
    if not isinstance(query, str) or len(query) > MAX_QUERY:
        raise RcError("bad_request", f"query must be at most {MAX_QUERY} characters of text")
    return tuple(folded(query).split())


def _folder(params: dict[str, Any]) -> str | None:
    cwd = params.get("cwd")
    if cwd is None:
        return None
    if not isinstance(cwd, str) or not cwd:
        raise RcError("bad_request", "cwd must be a path")
    return cwd


def _limit(params: dict[str, Any]) -> int:
    limit = params.get("limit", DEFAULT_LIMIT)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise RcError("bad_request", f"limit must be a number from 1 to {MAX_LIMIT}")
    return limit


# ---------------------------------------------------------------- the cursor


def _digest(agent: str, words: tuple[str, ...], cwd: str | None) -> str:
    """What a cursor is bound to: a page goes on from another only when both ask for the same."""
    asked = json.dumps([agent, words, cwd], ensure_ascii=False)
    return hashlib.sha256(asked.encode("utf-8")).hexdigest()[:16]


def _cursor(position: Any, asked: str) -> str:
    raw = json.dumps([asked, position], separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _position(cursor: Any, asked: str) -> Any:
    if cursor is None:
        return None
    if not isinstance(cursor, str):
        raise bad_cursor()
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        found = json.loads(raw)
    except ValueError as exc:
        raise bad_cursor() from exc
    if not isinstance(found, list) or len(found) != 2 or found[0] != asked or found[1] is None:
        raise bad_cursor()
    return found[1]
