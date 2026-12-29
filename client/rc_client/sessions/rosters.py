"""Keeps `Session.subagents` true for every Claude session in the apps (amendment A76).

A subagent writes nothing into the session's own transcript as it works or
ends, so the list is read from the subagents' files on every tail pass, for a
session a terminal holds and for one the device drives alike. Only a list that
changed is published, and publishing it is no activity: the session keeps its
place among the others.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection

from ..agents.claude.roster import ClaudeRoster
from ..agents.roster import summary_of
from ..logging_setup import logger
from .hub import SessionEntry

log = logger("rc_client.sessions")


class ClaudeRosters:
    """The readers of the sessions being watched, by session id."""

    def __init__(self) -> None:
        self._readers: dict[str, ClaudeRoster] = {}

    def keep(self, session_ids: Collection[str]) -> None:
        """Forget the sessions no longer watched."""
        for session_id in [known for known in self._readers if known not in session_ids]:
            del self._readers[session_id]

    async def report(self, entry: SessionEntry, transcript: str) -> None:
        """Read one session's subagents and publish the list where it changed."""
        session_id = entry.session.session_id
        reader = self._readers.get(session_id)
        if reader is None:
            reader = self._readers[session_id] = ClaudeRoster.for_transcript(transcript)
        try:
            agents = await asyncio.to_thread(reader.read)
        except Exception:
            log.exception("the subagents of a session could not be read")
            return
        await entry.channel.publish_subagents(summary_of(agents))
