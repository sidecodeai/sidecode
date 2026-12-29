"""`session.file`: one file of this computer, read in pieces for a preview in an app (A77).

An agent names files in its replies, and the person reading them in an app is not at the computer.
What an app asks for is read and handed over; nothing is written, and nothing about it is kept.
"""

from __future__ import annotations

import base64
import errno
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .errors import RcError
from .git import files_ending_in

#: One reply carries this much of the file, so that a long one never holds up a session's events.
PIECE_BYTES = 512 * 1024
#: How much of the start tells what a file is.
HEAD_BYTES = 8 * 1024
PATH_MAX_BYTES = 4096

Kind = Literal["image", "text", "other"]

#: What no text holds: every control character but tab, line feed, form feed, carriage return and
#: the escape that colours a log.
_NOT_TEXT = frozenset(range(0x20)) - {0x09, 0x0A, 0x0C, 0x0D, 0x1B} | {0x7F}


@dataclass(frozen=True, slots=True)
class Ask:
    """What `session.file` asks for: a path as an agent wrote it, and from where to read on."""

    path: str
    offset: int
    modified: int | None


def parse_ask(params: dict[str, Any]) -> Ask:
    path = params.get("path")
    offset = params.get("offset", 0)
    modified = params.get("modified")
    if not isinstance(path, str) or not path.strip():
        raise RcError("bad_request", "path is required")
    if "\0" in path or len(path.encode("utf-8", "surrogatepass")) > PATH_MAX_BYTES:
        raise RcError("bad_request", "that is not a path")
    if not _is_count(offset) or not (modified is None or _is_count(modified)):
        raise RcError("bad_request", "offset and modified are whole numbers from 0")
    return Ask(path=path.strip(), offset=offset, modified=modified)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


async def find_file(path: str, cwd: str) -> Path:
    """The file an agent working in `cwd` means by `path`.

    A relative path is looked for in `cwd` first. Agents often write no more than the end of one,
    so a path that is not there is the one file of the repository that ends in it, if just one does.
    """
    try:
        named = Path(path).expanduser()
    except RuntimeError as exc:
        raise RcError("not_found", f"no such file: {path}") from exc
    if named.is_absolute():
        return named
    if not cwd:
        raise RcError("not_found", f"no such file: {path}")
    here = Path(cwd) / named
    if os.path.lexists(here) or ".." in named.parts:
        return here
    found = await files_ending_in(cwd, str(named))
    if len(found) > 1:
        raise RcError("not_found", f"{len(found)} files end in {path}; use a full path")
    return found[0] if found else here


def read_piece(path: Path, offset: int = 0, modified: int | None = None) -> dict[str, Any]:
    """One piece of `path` from `offset` on: what the file is, and where the next piece starts."""
    descriptor = _open(path)
    try:
        facts = os.fstat(descriptor)
        if stat.S_ISDIR(facts.st_mode):
            raise RcError("not_found", f"that is a folder: {path}")
        if not stat.S_ISREG(facts.st_mode):
            raise RcError("not_found", f"not a file: {path}")
        written = facts.st_mtime_ns // 1_000_000
        if modified is not None and modified != written:
            raise RcError("conflict", "the file changed while it was being read")
        return _piece(descriptor, path, facts.st_size, written, offset)
    except OSError as exc:
        raise RcError("internal", f"cannot read {path}: {exc.strerror or exc}") from exc
    finally:
        os.close(descriptor)


def _open(path: Path) -> int:
    try:
        # A pipe with nobody at its other end would otherwise hold the open for good.
        return os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except PermissionError as exc:
        raise RcError("forbidden", f"permission denied: {path}") from exc
    except OSError as exc:
        if exc.errno in {errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENAMETOOLONG}:
            raise RcError("not_found", f"no such file: {path}") from exc
        raise RcError("internal", f"cannot open {path}: {exc.strerror or exc}") from exc


def _piece(descriptor: int, path: Path, size: int, written: int, offset: int) -> dict[str, Any]:
    kind, mime = what_is(os.pread(descriptor, HEAD_BYTES, 0))
    answer: dict[str, Any] = {
        "path": os.path.realpath(path),
        "size": size,
        "modified": written,
        "kind": kind,
    }
    if kind == "other":
        return answer
    if offset > size:
        raise RcError("bad_request", "offset is past the end of the file")
    data = os.pread(descriptor, min(PIECE_BYTES, size - offset), offset)
    reached = offset + len(data)
    answer["data"] = base64.b64encode(data).decode("ascii")
    answer["next"] = reached if data and reached < size else None
    if mime:
        answer["mime"] = mime
    return answer


def what_is(head: bytes) -> tuple[Kind, str | None]:
    """What a file is by how it begins; its name can say anything."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image", "image/gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image", "image/webp"
    if head.startswith(b"%PDF-") or not _NOT_TEXT.isdisjoint(head):
        return "other", None
    return "text", None
