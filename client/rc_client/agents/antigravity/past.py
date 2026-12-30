"""Antigravity's conversations, from the list `agy` keeps of them (A81).

It is the list the device reads for the newest ones anyway (`listing.py`), with every conversation
of the account's store in it, so a page is taken out of what was read last. Nothing in it is a
conversation's own rows: `agy` gives those only when it opens one, which the first message makes it
do, all from the beginning (`opening.py`). An opened session says so in a notice.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...attachments import without_paths
from ...models import now_ms
from ..base import Emit
from ..past import OpenedSession, PastPage, PastQuery, PastSession, page_of, title_line
from .conversations import published_cwd
from .listing import Listed

if TYPE_CHECKING:  # pragma: no cover - imported for types only
    from .service import AntigravityService

EARLIER_ROWS = "Earlier messages appear here once you send a message."


async def page(service: AntigravityService, binary: str, query: PastQuery) -> PastPage:
    listed = await service.last_list(binary)
    return page_of(map(_past, listed.values()), query)


async def open_session(
    service: AntigravityService, binary: str, session_id: str
) -> OpenedSession | None:
    listed = (await service.last_list(binary)).get(session_id)
    if listed is None:
        return None
    notice = Emit("notice", {"level": "info", "text": EARLIER_ROWS, "ts": now_ms()})
    return OpenedSession(_past(listed), events=[notice])


def _past(listed: Listed) -> PastSession:
    return PastSession(
        session_id=listed.session_id,
        cwd=published_cwd(listed),
        # `agy` takes the first message for a title, with the paths of what was attached to it.
        title=title_line(without_paths(listed.title)),
        updated_at=listed.updated_ms,
    )
