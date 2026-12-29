"""`device.upload`: a file on its way to this computer, ahead of the message it is for (A78).

An app sends a file of any size in pieces, and each is written to disk as it comes, so nothing here
ever holds more of a file than one of them. What has arrived of one is `<state>/uploads/<id>.part`,
whose length says where to go on from, after a lost connection and after a restart alike; a whole
file is `<id>`. The message that names it takes it into its own folder (`attachments`), and puts it
back when it does not reach its agent. A file that is never finished goes after a day, one that no
message takes after a week. No name is written or logged: the app says it with the message.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import errno
import os
import re
import shutil
import stat
import time
import weakref
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import state_dir
from .errors import RcError
from .logging_setup import logger

log = logger("rc_client.uploads")

PIECE_BYTES = 512 * 1024
#: How long what arrived of a file waits for the rest, and a whole one for its message.
UNFINISHED_AGE = 24 * 3600.0
WHOLE_AGE = 7 * 24 * 3600.0
#: What a large file leaves free on the disk. A small one needs only as much again as it is.
KEEP_FREE = 1024 * 1024 * 1024
LINKED_ROOT = "uploads are refused: the uploads folder on this device is a link"

_ID = re.compile(r"[0-9a-f]{32}")
_PART = ".part"
_NO_ROOM = {errno.ENOSPC, errno.EDQUOT}


@dataclass(frozen=True, slots=True)
class Piece:
    """Some bytes of a file, from `offset` on; none of them asks how much of it is here."""

    upload_id: str
    offset: int
    size: int
    data: bytes


class Uploads:
    """Takes the pieces of each file in the order they came, and different files side by side."""

    def __init__(self) -> None:
        self._turns: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()

    async def piece(self, params: dict[str, Any]) -> dict[str, Any]:
        piece = parse_piece(params)
        async with self._turn(piece.upload_id):
            return {"received": await asyncio.to_thread(receive, piece)}

    async def cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        upload_id = parse_id(params.get("upload_id"))
        async with self._turn(upload_id):
            await asyncio.to_thread(forget, upload_id)
        return {}

    def _turn(self, upload_id: str) -> asyncio.Lock:
        """The file's lock, which lets its waiters through first come, first served."""
        return self._turns.setdefault(upload_id, asyncio.Lock())


def root() -> Path:
    """Where files wait, in a state directory resolved once, as the attachments' folder is."""
    return Path(os.path.realpath(state_dir())) / "uploads"


def parse_id(value: Any) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise RcError("bad_request", "upload_id is 32 lowercase hexadecimal digits")
    return value


def parse_piece(params: dict[str, Any]) -> Piece:
    upload_id = parse_id(params.get("upload_id"))
    offset, size = _count(params.get("offset")), _count(params.get("size"))
    encoded = params.get("data")
    if not isinstance(encoded, str):
        raise RcError("bad_request", "data is required")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise RcError("bad_request", "data is not valid base64") from exc
    if len(data) > PIECE_BYTES:
        raise RcError("too_large", f"a piece is limited to {PIECE_BYTES // 1024} KiB")
    if offset + len(data) > size:
        raise RcError("bad_request", "the piece goes past the end of the file")
    return Piece(upload_id, offset, size, data)


def _count(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise RcError("bad_request", "offset and size are whole numbers from 0")
    return value


def receive(piece: Piece) -> int:
    """Keep a piece that goes on where the file ends here, and say how much of it is here now."""
    whole = root() / piece.upload_id
    part = whole.with_suffix(_PART)
    held = _size(whole)
    if held is not None:
        if held != piece.size:
            raise RcError("conflict", "that file is here already, with another size")
        return held
    received = _size(part)
    if piece.offset == (received or 0) and (piece.data or piece.size == 0):
        received = _append(part, piece)
    if received == piece.size:
        os.replace(part, whole)
    return received or 0


def _append(part: Path, piece: Piece) -> int:
    if piece.offset == 0:
        _check_room(piece.size)
    try:
        private_dir(part.parent)
        flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
        descriptor = os.open(part, flags, 0o600)
        try:
            _write_at(descriptor, piece)
        finally:
            os.close(descriptor)
    except OSError as exc:
        if exc.errno in _NO_ROOM:
            raise _no_room(piece.size) from exc
        raise RcError("internal", "could not store the file") from exc
    return piece.offset + len(piece.data)


def _write_at(descriptor: int, piece: Piece) -> None:
    """Write the whole piece or none of it: the file's length is what says how much is here."""
    done = 0
    try:
        while done < len(piece.data):
            done += os.pwrite(descriptor, piece.data[done:], piece.offset + done)
    except OSError:
        os.ftruncate(descriptor, piece.offset)
        raise


def _check_room(size: int) -> None:
    free = _free()
    if free is not None and size + min(size, KEEP_FREE) > free:
        raise _no_room(size)


def _no_room(size: int) -> RcError:
    free = _free()
    left = "" if free is None else f", and {_in_words(free)} are free"
    why = f"the computer's disk has no room for the file: it is {_in_words(size)}{left}"
    return RcError("too_large", why)


def _in_words(size: int) -> str:
    """A size as macOS and the disk makers count it, in thousands."""
    amount, unit = float(size), "bytes"
    for larger in ("KB", "MB", "GB", "TB"):
        if amount < 1000:
            break
        amount, unit = amount / 1000, larger
    return f"{amount:.0f} {unit}" if unit == "bytes" or amount >= 100 else f"{amount:.1f} {unit}"


def _free() -> int | None:
    """How much of the disk is free; None where the system does not say."""
    try:
        return shutil.disk_usage(os.path.realpath(state_dir().parent)).free
    except OSError:
        return None


def size_of(upload_id: str) -> int:
    """The size of a whole file that waits here; `not_found` while there is none."""
    size = _size(root() / parse_id(upload_id))
    if size is None:
        raise RcError("not_found", "a file of the message is not on this computer; send it again")
    return size


def take(upload_id: str, target: Path) -> int:
    """Move a waiting file into a message's folder, and say how large it is."""
    size = size_of(upload_id)
    os.rename(root() / upload_id, target)
    # Its week in the message's folder begins now, however long it waited.
    os.utime(target)
    return size


def put_back(upload_id: str, path: str) -> None:
    """The message did not reach its agent: its file waits for the next try, or for the sweep."""
    try:
        private_dir(root())
        os.rename(path, root() / upload_id)
    except OSError as exc:
        # Gone, most likely with the session it was for: the app is told so if it tries again.
        log.info("a file could not be put back", error=type(exc).__name__)


def forget(upload_id: str) -> None:
    """Delete what is here of a file that will not be sent."""
    if root().is_symlink():
        return
    whole = root() / upload_id
    for path in (whole, whole.with_suffix(_PART)):
        path.unlink(missing_ok=True)


def sweep(keep: Collection[str] = (), now: float | None = None) -> int:
    """Delete the files nothing came for in time, except those a held message names."""
    folder = root()
    if folder.is_symlink() or not folder.is_dir():
        return 0
    moment = time.time() if now is None else now
    gone = 0
    for path in folder.iterdir():
        age = UNFINISHED_AGE if path.suffix == _PART else WHOLE_AGE
        try:
            if path.name in keep or path.lstat().st_mtime >= moment - age:
                continue
            path.unlink()
        except OSError:
            continue
        gone += 1
    if gone:
        log.info("uploads swept", files=gone)
    return gone


def private_dir(path: Path) -> None:
    """Make `path` an owner-only folder, refusing a link where one belongs."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise NotADirectoryError(f"{path.name} is a link, not a folder")
    path.chmod(0o700)


def _size(path: Path) -> int | None:
    """The size of a regular file, or None where there is none."""
    if path.parent.is_symlink():
        raise RcError("internal", LINKED_ROOT)
    try:
        info = path.lstat()
    except OSError:
        return None
    return info.st_size if stat.S_ISREG(info.st_mode) else None
