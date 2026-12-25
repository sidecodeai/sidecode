"""``get_project_summary``: where a project stands, from summaries of its open sessions (A74).

A call looks up the project's sessions, has their summaries and the overview brought up to date
while it can wait (``rc_gateway/summaries``), and looks again before it answers. What the first
look found is what the summaries are measured against, so a session that keeps talking is still
``current`` when all it had said by then is in its summary. What the second look finds is what is
told: a session that left meanwhile is not, and neither is an overview that holds something of it.

An account the deployment's policy keeps from summaries is told so before anything is looked up. One
that has used up its allowance is not refused: it gets the summaries there are, and why the rest is
behind.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ...board.policy import BILLING_NOT_CONFIGURED, SUBSCRIPTION_REQUIRED, UNSUPPORTED
from ...devices import DeviceRecord
from ...live.digest import UNTRUSTED_NOTICE
from ...summaries.folders import Project, folder_of
from ...summaries.limits import SESSIONS_PER_PROJECT
from ...summaries.overview import Kept
from ...summaries.service import SummaryService
from ...summaries.status import BEHIND, CURRENT, UPDATING, Standing, worst
from ...summaries.summary import Point
from . import args as read
from . import errors
from .account import Account
from .errors import ToolFailure
from .text import iso, line
from .views import LABEL_CHARS, NEEDS_YOU, PATH_CHARS, session_row
from .waits import BUSY_STATES, WAIT_DEFAULT_SECONDS, WAIT_MAX_SECONDS

Frame = dict[str, Any]

#: The policy's refusals that leave a call nothing to answer, in the words a client is told.
REFUSALS = {
    SUBSCRIPTION_REQUIRED: errors.SUMMARIES_PLAN,
    BILLING_NOT_CONFIGURED: errors.SUMMARIES_UNAVAILABLE,
    UNSUPPORTED: errors.SUMMARIES_UNAVAILABLE,
}


@dataclass(frozen=True)
class Look:
    """The project as the gateway's index has it at one moment."""

    computers: list[DeviceRecord]
    #: The sessions a summary covers, newest first, and how many others there are.
    open: list[Frame]
    closed: int


@dataclass(frozen=True)
class Row:
    session: Frame
    standing: Standing


@dataclass(frozen=True)
class Whole:
    """The project's overview, how far it goes and, when it is behind, why."""

    kept: Kept | None
    status: str
    reason: str | None = None
    retry_after_seconds: int | None = None


async def get_project_summary(account: Account, summaries: SummaryService, args: Frame) -> Frame:
    _refuse(await summaries.refusal(account.username))
    folder = line(read.required_text(args, "folder"), PATH_CHARS)
    if not folder:
        raise ToolFailure("folder is required.")
    computer_id = read.optional_text(args, "computer_id")
    timeout = read.integer(
        args, "timeout_seconds", default=WAIT_DEFAULT_SECONDS, low=0, high=WAIT_MAX_SECONDS
    )
    until, ends = summaries.deadline(timeout), summaries.ends(account.username)
    project = Project(account.username, computer_id, folder_of(folder))
    asked = (await _look(account, summaries, project)).open[:SESSIONS_PER_PROJECT]
    done = await summaries.bring_up_to_date(project, asked, until, ends)
    now = await _look(account, summaries, project)
    # Everything from here on is read from memory at one moment.
    rows = _rows(summaries, asked, now.open)
    whole = _whole(summaries, project, now, rows, done)
    # The policy may have learned only from the billing side that there can be no summaries.
    for reason in (whole.reason, *(row.standing.reason for row in rows)):
        _refuse(reason)
    return _result(account, folder, now, rows, whole)


def _refuse(reason: str | None) -> None:
    if reason in REFUSALS:
        raise ToolFailure(REFUSALS[reason])


async def _look(account: Account, summaries: SummaryService, project: Project) -> Look:
    if project.computer_id is None:
        computers = await account.computers()
    else:
        computers = [await account.computer(project.computer_id)]
    found = await account.state.index.list_sessions(
        device_ids=[record.device_id for record in computers]
    )
    # A folder is compared as list_sessions shows it, which is what a client passes back.
    inside = [
        session
        for session in found
        if project.folder.holds(folder_of(line(session.get("cwd"), PATH_CHARS)))
    ]
    if not inside:
        raise ToolFailure(errors.PROJECT_NOT_FOUND)
    kept = [session for session in inside if summaries.in_picture(session)]
    return Look(computers, kept, len(inside) - len(kept))


def _rows(
    summaries: SummaryService, asked: Sequence[Frame], open_now: Sequence[Frame]
) -> list[Row]:
    """The sessions that were asked for and are still open, as they are now."""
    before = {str(session["session_id"]): session for session in asked}
    rows = []
    for session in open_now:
        found = before.get(str(session["session_id"]))
        standing = None if found is None else summaries.standing(found)
        if standing is not None:
            rows.append(Row(session, standing))
    return rows


def _result(
    account: Account,
    folder: str,
    now: Look,
    rows: Sequence[Row],
    whole: Whole,
) -> Frame:
    names = {record.device_id: record.name for record in now.computers}
    listed = {str(row.session["device_id"]) for row in rows}
    return {
        "project": {
            "folder": folder,
            "computers": [
                {
                    "id": record.device_id,
                    "name": line(record.name, LABEL_CHARS),
                    "online": account.online(record.device_id),
                }
                for record in now.computers
                if record.device_id in listed
            ],
        },
        "status": worst([whole.status, *(row.standing.status for row in rows)]),
        "sessions_open": len(now.open),
        "sessions_running": sum(session.get("state") in BUSY_STATES for session in now.open),
        "sessions_needing_you": sum(session.get("state") in NEEDS_YOU for session in now.open),
        "sessions_closed": now.closed,
        "overview_status": whole.status,
        "overview_reason": whole.reason,
        "overview_retry_after_seconds": whole.retry_after_seconds,
        "overview_made_at": None if whole.kept is None else iso(whole.kept.made_at),
        "untrusted": {"overview": None if whole.kept is None else _overview_view(whole.kept)},
        "sessions": [_row_view(row, names) for row in rows],
        "more": len(now.open) > len(rows),
        "notice": UNTRUSTED_NOTICE,
    }


def _whole(
    summaries: SummaryService, project: Project, now: Look, rows: Sequence[Row], done: bool
) -> Whole:
    """The project's overview, and whether it says what the summaries in ``rows`` do."""
    kept = summaries.overview(project, now.open)
    if not done:
        return Whole(kept, UPDATING)
    told = {
        str(row.session["session_id"]): row.standing.summary
        for row in rows
        if row.standing.summary is not None
    }
    if kept is None and not told:
        # There is nothing to make one of: it is as far as the sessions are, whose rows say why.
        return Whole(None, worst(row.standing.status for row in rows))
    if kept is not None and kept.holds(told):
        return Whole(kept, CURRENT)
    held = summaries.overview_held(project)
    # With nothing in its way the next call has a new one written.
    return Whole(kept, UPDATING) if held is None else Whole(kept, BEHIND, *held)


def _overview_view(kept: Kept) -> Frame:
    overview = kept.overview
    return {
        "text": overview.text,
        "progress": [_point_view(point) for point in overview.progress],
        "conclusions": [_point_view(point) for point in overview.conclusions],
        "attention": [{"kind": point.kind, **_point_view(point)} for point in overview.attention],
    }


def _point_view(point: Point) -> Frame:
    return {"text": point.text, "session_ids": list(point.session_ids)}


def _row_view(row: Row, names: dict[str, str]) -> Frame:
    standing, summary = row.standing, row.standing.summary
    return {
        **session_row(row.session, names),
        "summary_status": standing.status,
        "reason": standing.reason,
        "retry_after_seconds": standing.retry_after_seconds,
        "read_percent": standing.read_percent,
        "summary_made_at": iso(standing.made_at),
        "untrusted": {
            "state_detail": line(row.session.get("state_detail"), 300),
            "summary": None if summary is None else summary.text,
            "attention": [
                {"kind": item.kind, "text": item.text}
                for item in (() if summary is None else summary.attention)
            ],
        },
    }
