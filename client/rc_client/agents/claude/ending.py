"""Ending a Claude Code CLI a terminal runs a session in, on Close from an app (A61, A72).

The CLI is the one the bridge registered, for a session the device is attached
to, or the one a fresh look at the terminals finds in it: the one the last scan
paired with it may have gone since. Either can be in another session by now, as
its hook or Claude Code's own record of it says, and is left there: nothing of
this session is left to end then. An idle CLI with an empty prompt box is quit as
the person would quit it, `/exit` typed into the terminal the device's shim owns;
any other gets Escape for a running turn (A42) and SIGTERM, and so does one whose
`/exit` ends in a dialog of its own. A CLI an IDE runs in a panel is not the
device's to end: Claude Code's own record of it names another entrypoint than
`cli`. One started at a terminal is, whether or not that terminal is still there.

A session Claude Code keeps running in the background is stopped the way Claude
Code stops one (`background.py`), never with a signal.
"""

from __future__ import annotations

import asyncio
import contextlib
import os

from ...errors import RcError
from ...logging_setup import logger
from ...procscan import Proc
from ...sessions import ending
from ...sessions.typist import Typist
from ..registry import CloseSpec
from . import background, holders, live

log = logger("rc_client.claude.ending")


async def close_terminal(spec: CloseSpec) -> bool:
    # Taken with the CLI: its bridge can close while the rest of this is looked up.
    job_id = spec.entry.shared.attachment.job_id if spec.entry.shared is not None else ""
    found = await _the_cli(spec)
    if found is None:
        return True
    pid, identity = found
    proc = await ending.the_process(pid, holders.runs_claude, identity)
    if proc is None:
        return True
    records = await asyncio.to_thread(live.read_records)
    record = live.verified(records, proc.pid, proc.start, job_id)
    if _moved_on(spec, proc, record):
        return True
    if record is not None and record.background:
        return await background.stop(spec, proc.pid, record.job_id)
    entrypoint = record.entrypoint if record is not None else ""

    def expected(cli: Proc) -> bool:
        return holders.looks_like_claude(cli) and holders.started_at_a_terminal(cli, entrypoint)

    if not expected(proc):
        raise RcError("unsupported", ending.CANNOT)
    if spec.entry.shared is not None and await ending.quits(spec, proc.pid, _ask(spec)):
        return True
    return await ending.terminate(spec, proc, expected)


def _moved_on(spec: CloseSpec, proc: Proc, record: live.LiveRecord | None) -> bool:
    """Whether the CLI is in another session by now, as the later of its hook and its record says.

    Its bridge is still in this one when it has no hook of the device's, or when that is heard
    while the close is under way: the bridge is moved under the lock that the close holds.
    """
    here = spec.session.session_id
    heard = spec.shared.hub.bindings.get(proc.pid)
    if heard is not None and not heard.is_process(proc.pid, proc.start):
        heard = None
    if heard is not None and (record is None or record.updated_at <= heard.at):
        return heard.start.session_id != here
    return record is not None and record.session_id != here


async def _the_cli(spec: CloseSpec) -> tuple[int, tuple[int, str] | None] | None:
    """The pid of the CLI in this session, and its start when known; None when none is left.

    Without a bridge it is found by name, as Claude Code's record or the CLI's own hook gives it,
    or is the one the last scan paired with the session, unless that one is in another by now. One
    nobody can name was paired by its directory alone, and is this session's only while no other
    there was used after it. A session the device never knew a process of may also be in a CLI
    nobody can name, which is not ruled out while one runs in its directory.
    """
    entry, hub = spec.entry, spec.shared.hub
    if entry.shared is not None:
        return entry.shared.attachment.pid, None
    session_id, known = spec.session.session_id, entry.holder_pid is not None
    scan = hub.bindings.refine(await holders.scan_holders(cwds=not known))
    ref = holders.SessionRef(session_id, pid=entry.holder_pid, identity=entry.holder_identity)
    holder = scan.assign([ref]).get(session_id)
    if holder is not None and holder.session_id in (None, session_id):
        if holder.session_id is None and not holder.attachable and _used_since(spec):
            raise RcError("unsupported", ending.CANNOT)
        return holder.pid, holder.identity
    if not scan.complete:
        raise RcError("conflict", ending.UNREADABLE)
    if not known and _one_may_be_in_it(scan, spec):
        raise RcError("unsupported", ending.CANNOT)
    return None


def _used_since(spec: CloseSpec) -> bool:
    """Whether another session of this directory, in no CLI the device knows, was used later.

    A CLI that only the directory pairs with a session is in that one then. One in the Archive
    does not count: what moved it last can be its being put there. Nor does one nobody has used
    since a terminal let go of it: that moved it.
    """
    session = spec.session
    directory = os.path.realpath(session.cwd)
    return any(
        other.session.agent == session.agent
        and other.session.control == "none"
        and not other.session.archived
        and other.session.updated_at > max(session.updated_at, other.let_go_at)
        and os.path.realpath(other.session.cwd) == directory
        for other in spec.shared.hub.entries.values()
    )


def _one_may_be_in_it(scan: holders.HolderScan, spec: CloseSpec) -> bool:
    """Whether a CLI the device knows no session of runs in this session's directory."""
    directory = os.path.realpath(spec.session.cwd)
    known = {entry.holder_pid for entry in spec.shared.hub.entries.values()}
    return any(
        holder.cwd is not None and os.path.realpath(holder.cwd) == directory
        for holder in scan.holders
        if holder.session_id is None and holder.pid not in known
    )


async def _ask(spec: CloseSpec) -> bool:
    """Have the CLI quit as the person would, if it can be asked; if not, stop its turn first.

    `/exit` goes into the terminal the shim owns, when its CLI is idle with nothing typed. The
    turn is stopped with Escape, as the person would (A42); a dialog on screen is no turn.
    """
    link = spec.shared.link_for(spec.entry)
    if link is None:
        return False
    typist = Typist(spec.entry, link, spec.shared)
    if await typist.exit():
        log.info("typed /exit into a terminal Claude Code to close its session")
        return True
    with contextlib.suppress(RcError):
        await typist.interrupt()
    return False
