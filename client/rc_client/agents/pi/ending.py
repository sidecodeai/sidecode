"""Ending a pi a terminal runs a session in, on Close from an app (A61, A72).

The device's extension runs inside that pi, so it is asked to shut the process
down the way pi does it, `ctx.abort()` then `ctx.shutdown()`. An extension from
before A61 does not know the command, and one that is stuck does not carry it
out: the pid its `hello` gave is ended with a signal then. A pi whose extension
let go while an earlier close was waiting for it is looked for by that pid.
"""

from __future__ import annotations

from ...errors import RcError
from ...logging_setup import logger
from ...procscan import Proc, runs_one_of
from ...sessions import ending
from ..registry import CloseSpec
from . import frames
from .link import PiLink
from .terminal import PiTerminalSession

log = logger("rc_client.pi.ending")

PROGRAMS = frozenset({"pi"})
# How long the extension may take to say it is shutting pi down.
SHUTDOWN_REPLY = 3.0


def runs_pi(proc: Proc) -> bool:
    return runs_one_of(proc, PROGRAMS)


at_a_terminal = ending.on_a_terminal(runs_pi)


async def close_terminal(spec: CloseSpec) -> bool:
    entry = spec.entry
    link = entry.runner.link if isinstance(entry.runner, PiTerminalSession) else None
    if link is None and entry.holder_pid is None:
        return True
    pid = link.hello.pid if link is not None else entry.holder_pid
    proc = await ending.the_process(pid, at_a_terminal)
    if proc is None:
        return True
    if link is not None and await ending.quits(spec, proc.pid, _shut_down(link)):
        return True
    return await ending.terminate(spec, proc, at_a_terminal)


async def _shut_down(link: PiLink) -> bool:
    """Ask the extension to shut pi down; False when it cannot be asked, so a signal must do.

    The link going away is the answer as much as a reply is: pi shut down before
    its reply was written.
    """
    try:
        await link.command(frames.SHUTDOWN, timeout=SHUTDOWN_REPLY)
    except RcError as exc:
        if exc.code == "agent_unavailable":
            return True
        log.info("the pi extension did not shut pi down; ending it with a signal", code=exc.code)
        return False
    return True
