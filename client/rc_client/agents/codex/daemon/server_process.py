"""Whether the shared app-server goes on while this client restarts (A86).

It is a process of its own, so a turn in it does not end because the client does. One case is
different. On Linux the client runs as a systemd service, and whatever it starts lives in the
service's control group, in which systemd ends every process when the service stops. A server that
somebody else started, in a terminal or as a service of its own, is in another group, and so is one
that the client has put into a scope of its own (`control.py`).
"""

from __future__ import annotations

import os
import re
import socket
import struct
import sys
from pathlib import Path

from websockets.asyncio.client import ClientConnection

PROC = Path("/proc")
# What Linux tells of the process on the other end of a Unix socket: its pid, its user, its group.
PEER = struct.Struct("3i")
# The hierarchies that systemd keeps its services in: its own one, and the only one of cgroup v2.
SYSTEMD_HIERARCHIES = ("name=systemd", "")
# The user's systemd is a service of the system's, and the groups of its own services are in it.
USER_SERVICE = re.compile(r".*/user@\d+\.service/.*\.service")


def goes_on_without_us(connection: ClientConnection) -> bool:
    """Whether the server behind this connection is still there once this client's service ended."""
    # Only Linux has the option, and a return of its own for the others is unreachable to a type
    # check that is run there.
    goes_on = True
    if sys.platform == "linux":
        peer = connection.transport.get_extra_info("socket")
        try:
            answer = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, PEER.size)
            goes_on = outside_our_group(PEER.unpack(answer)[0])
        except OSError:
            goes_on = False
    return goes_on


def outside_our_group(pid: int, proc: Path = PROC) -> bool:
    """Whether the end of this process's own service leaves that process alone.

    One that Linux names no pid for runs in another container. Where nothing says which group a
    process is in, it is taken to be in ours: an update waits for the turn then, as it did before.
    """
    if pid == 0:
        return True
    ours, theirs = _group(os.getpid(), proc), _group(pid, proc)
    if ours is None or theirs is None:
        return False
    # Nothing is started or stopped with the root group: the client is no service there.
    return ours == "/" or not f"{theirs}/".startswith(f"{ours}/")


def in_a_user_service() -> bool:
    """Whether this client is a service of the user's own systemd, as `service install` makes it.

    That is where whatever it starts ends with it, and where the same systemd runs things beside
    it. In a login session neither holds: nothing ends with the client there, and the client may go
    on after the logout with which the user's systemd ends.
    """
    return USER_SERVICE.fullmatch(_group(os.getpid(), PROC) or "") is not None


def _group(pid: int, proc: Path) -> str | None:
    """The control group of one process, from the lines `<number>:<hierarchy>:<path>`."""
    try:
        lines = (proc / str(pid) / "cgroup").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    groups: dict[str, str] = {}
    for line in lines:
        _, _, rest = line.partition(":")
        hierarchy, found, path = rest.partition(":")
        if found:
            groups[hierarchy] = path
    return next((groups[name] for name in SYSTEMD_HIERARCHIES if name in groups), None)
