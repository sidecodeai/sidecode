"""Amendment A78: a file of any size arrives in pieces, and the message that names it takes it."""

from __future__ import annotations

import asyncio
import base64
import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from rc_client import attachments, uploads
from rc_client.agents.antigravity import prompt as agy_prompt
from rc_client.agents.pi import prompt as pi_prompt
from rc_client.config import state_dir
from rc_client.errors import RcError
from rc_client.uploads import Piece, Uploads
from tests.helpers import load_fixture
from tests.test_hub import add_session, build_hub

CLIP = "5f0c1b7e9a3d4c68b2e7f1a90d6c4e83"
OTHER = "0123456789abcdef0123456789abcdef"
DAY = 24 * 3600.0
MIB = 1024 * 1024


def piece(offset: int, size: int, data: bytes, upload_id: str = CLIP) -> dict[str, Any]:
    encoded = base64.b64encode(data).decode()
    return {"upload_id": upload_id, "offset": offset, "size": size, "data": encoded}


def waiting(data: bytes, upload_id: str = CLIP) -> str:
    """A whole file that waits for its message."""
    assert uploads.receive(Piece(upload_id, 0, len(data), data)) == len(data)
    return upload_id


def sparse(size: int, upload_id: str = CLIP) -> str:
    """A whole file that is as long as it says and takes no room on the disk."""
    uploads.private_dir(uploads.root())
    with (uploads.root() / upload_id).open("wb") as handle:
        handle.truncate(size)
    return upload_id


def named(upload_id: str = CLIP, name: str = "clip.mp4", mime: str = "video/mp4") -> dict[str, Any]:
    return {"name": name, "mime": mime, "upload_id": upload_id}


def files_waiting() -> list[str]:
    return sorted(path.name for path in uploads.root().iterdir())


# -------------------------------------------------------------------- pieces


async def test_pieces_sent_at_once_are_joined_in_their_order() -> None:
    service = Uploads()
    data = os.urandom(3000)
    asked = [service.piece(piece(at, 3000, data[at : at + 1000])) for at in (0, 1000, 2000)]
    replies = await asyncio.gather(*asked)
    assert [reply["received"] for reply in replies] == [1000, 2000, 3000]
    assert files_waiting() == [CLIP]
    assert (uploads.root() / CLIP).read_bytes() == data
    assert (uploads.root() / CLIP).stat().st_mode & 0o777 == 0o600


async def test_an_upload_goes_on_from_what_is_here_after_a_restart() -> None:
    await Uploads().piece(piece(0, 6, b"abc"))
    # A new process knows nothing but what is on the disk, and an empty piece asks it.
    later = Uploads()
    assert await later.piece(piece(0, 6, b"")) == {"received": 3}
    assert await later.piece(piece(0, 6, b"xyz")) == {"received": 3}, "a repeat changes nothing"
    assert await later.piece(piece(5, 6, b"f")) == {"received": 3}, "nor does one past a hole"
    assert await later.piece(piece(3, 6, b"def")) == {"received": 6}
    assert await later.piece(piece(3, 6, b"def")) == {"received": 6}
    assert (uploads.root() / CLIP).read_bytes() == b"abcdef"


async def test_an_empty_file_is_whole_with_one_empty_piece() -> None:
    assert await Uploads().piece(piece(0, 0, b"")) == {"received": 0}
    assert uploads.size_of(CLIP) == 0


async def test_asking_about_a_file_that_never_came_makes_nothing() -> None:
    assert await Uploads().piece(piece(0, 6, b"")) == {"received": 0}
    assert not uploads.root().exists()


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ({"upload_id": "../../etc/passwd"}, "bad_request"),
        ({"upload_id": CLIP.upper()}, "bad_request"),
        ({"offset": -1}, "bad_request"),
        ({"size": True}, "bad_request"),
        ({"size": 2}, "bad_request"),
        ({"data": "?"}, "bad_request"),
        ({"data": None}, "bad_request"),
        (piece(0, MIB, b"x" * (uploads.PIECE_BYTES + 1)), "too_large"),
    ],
)
async def test_a_piece_that_makes_no_sense_is_refused(said: dict[str, Any], code: str) -> None:
    with pytest.raises(RcError) as caught:
        await Uploads().piece({**piece(0, 3, b"abc"), **said})
    assert caught.value.code == code
    assert not uploads.root().exists()


def test_a_whole_file_has_one_size() -> None:
    waiting(b"abc")
    with pytest.raises(RcError) as caught:
        uploads.receive(Piece(CLIP, 0, 9, b""))
    assert caught.value.code == "conflict"


def test_the_disk_is_the_only_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file the disk has room for is taken, whatever its size; another is refused at once."""
    monkeypatch.setattr(uploads, "_free", lambda: 60 * 10**9)
    assert uploads.receive(Piece(CLIP, 0, 50 * 10**9, b"abc")) == 3
    with pytest.raises(RcError) as caught:
        uploads.receive(Piece(OTHER, 0, 80 * 10**9, b"abc"))
    assert caught.value.code == "too_large"
    assert caught.value.message == (
        "the computer's disk has no room for the file: it is 80.0 GB, and 60.0 GB are free"
    )
    assert files_waiting() == [f"{CLIP}.part"]


def test_a_disk_that_fills_up_meanwhile_keeps_what_was_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uploads.receive(Piece(CLIP, 0, 6, b"abc"))
    real = os.pwrite

    def full(descriptor: int, data: bytes, offset: int) -> int:
        real(descriptor, data[:1], offset)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "pwrite", full)
    with pytest.raises(RcError) as caught:
        uploads.receive(Piece(CLIP, 3, 6, b"def"))
    assert caught.value.code == "too_large"
    monkeypatch.setattr(os, "pwrite", real)
    assert uploads.receive(Piece(CLIP, 0, 6, b"")) == 3, "half a piece never counts"


async def test_a_cancelled_file_goes_whether_it_is_whole_or_not() -> None:
    service = Uploads()
    waiting(b"abc")
    await service.piece(piece(0, 6, b"abc", OTHER))
    for upload_id in (CLIP, OTHER, OTHER):
        assert await service.cancel({"upload_id": upload_id}) == {}
    assert files_waiting() == []


def test_an_uploads_folder_that_is_a_link_is_never_gone_through(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / CLIP).write_bytes(b"mine")
    state_dir().mkdir(parents=True, exist_ok=True)
    (state_dir() / "uploads").symlink_to(outside, target_is_directory=True)
    ways: list[Callable[[], object]] = [
        lambda: uploads.receive(Piece(CLIP, 0, 3, b"abc")),
        lambda: uploads.size_of(CLIP),
    ]
    for reach in ways:
        with pytest.raises(RcError) as caught:
            reach()
        assert caught.value.message == uploads.LINKED_ROOT
    uploads.forget(CLIP)
    assert uploads.sweep(now=time.time() + 30 * DAY) == 0
    assert (outside / CLIP).read_bytes() == b"mine"


def test_the_sweep_takes_what_nothing_came_for() -> None:
    uploads.receive(Piece(OTHER, 0, 6, b"abc"))
    waiting(b"abc")
    now = time.time()
    assert uploads.sweep(now=now + DAY / 2) == 0
    assert uploads.sweep(now=now + 2 * DAY) == 1, "a file nobody finished"
    assert files_waiting() == [CLIP]
    assert uploads.sweep(keep={CLIP}, now=now + 9 * DAY) == 0, "a queued message still names it"
    assert uploads.sweep(now=now + 9 * DAY) == 1


# ------------------------------------------------------------------ messages


def test_a_message_takes_its_file_and_puts_it_back_when_it_fails() -> None:
    waiting(b"a long film")
    [written] = attachments.materialise("sess-1", [named(name="my film.mp4")])
    assert (written.name, written.size) == ("my_film.mp4", 11)
    assert Path(written.path).read_bytes() == b"a long film"
    assert attachments.is_session_file("sess-1", written.path), "the agent may read it unasked"
    assert files_waiting() == [], "there is one copy of it"

    attachments.discard([written])
    assert files_waiting() == [CLIP]
    assert not Path(written.path).parent.exists()
    [again] = attachments.materialise("sess-1", [named()])
    assert Path(again.path).read_bytes() == b"a long film"


def test_a_message_with_one_bad_file_changes_nothing() -> None:
    waiting(b"abc")
    for bad, code in (
        (named(OTHER), "not_found"),
        ({"name": "a.txt", "mime": "text/plain", "data_base64": "?"}, "bad_request"),
        (named(), "bad_request"),
    ):
        with pytest.raises(RcError) as caught:
            attachments.materialise("sess-1", [named(), bad])
        assert caught.value.code == code
        assert files_waiting() == [CLIP]


def test_a_message_names_more_files_than_it_can_carry() -> None:
    carried = {"name": "a.txt", "mime": "text/plain", "data_base64": "QQ=="}
    many = [waiting(b"abc", f"{number:032x}") for number in range(attachments.MAX_FILES)]
    attachments.check([named(upload_id) for upload_id in many])
    for refused in ([named(many[0])] * (attachments.MAX_FILES + 1), [carried] * 9):
        with pytest.raises(RcError) as caught:
            attachments.check(refused)
        assert caught.value.code == "too_large"


async def test_a_queued_message_keeps_its_file_until_it_is_removed(tmp_path: Path) -> None:
    hub, _, registry = build_hub(tmp_path)
    entry = add_session(hub)
    await hub.send({"id": "first", "session_id": entry.session.session_id, "text": "first"})
    send = {
        **load_fixture("app/session.send.uploaded.json"),
        "session_id": entry.session.session_id,
    }
    with pytest.raises(RcError) as caught:
        await hub.send(send)
    assert caught.value.code == "not_found", "the app brings the file again"

    waiting(b"abc")
    assert (await hub.send(send))["accepted"] == "queued"
    assert hub.waiting_uploads() == {CLIP}
    assert files_waiting() == [CLIP]
    await hub.queue_remove({"session_id": send["session_id"], "queued_id": send["id"]})
    assert hub.waiting_uploads() == set()
    assert files_waiting() == []
    await hub.close()
    registry.close()


def test_the_sweep_leaves_a_large_file_a_day_and_a_waiting_one_for_good(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waiting(b"x" * 1000)
    [written] = attachments.materialise("sess-1", [named()])
    now = time.time()
    assert attachments.sweep(now=now + DAY / 2, cap=100).files == 0, "the agent may be reading it"
    assert attachments.sweep(now=now + 9 * DAY, cap=100, keep={written.path}).files == 0
    assert attachments.sweep(now=now + 2 * DAY, cap=100).files == 1

    # The cap follows the disk, so that a large file is not gone after a day where there is room.
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=400 * 10**9))
    assert attachments._cap() == 100 * 10**9
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=10**9))
    assert attachments._cap() == attachments.MAX_TOTAL_BYTES


# -------------------------------------------------------------------- agents


async def test_agy_gets_a_small_image_inside_and_a_large_file_as_a_link() -> None:
    items = [
        named(waiting(b"\x89PNG"), "shot.png", "image/png"),
        named(sparse(7 * MIB, OTHER), "huge.png", "image/png"),
        named(sparse(7 * MIB, "a" * 32), "build.log", "text/plain"),
    ]
    prompt = await agy_prompt.build("sess-1", "Look.", items)
    assert [block["type"] for block in prompt.blocks] == [
        "text",
        "image",
        "resource_link",
        "resource_link",
    ]
    assert base64.b64decode(prompt.blocks[1]["data"]) == b"\x89PNG"
    assert [item["size"] for item in prompt.shown] == [4, 7 * MIB, 7 * MIB]


async def test_pi_gets_a_small_image_inside_and_a_large_file_by_its_path() -> None:
    items = [
        named(sparse(7 * MIB, OTHER), "huge.png", "image/png"),
        named(waiting(b"\x89PNG"), "shot.png", "image/png"),
    ]
    prompt = await pi_prompt.build("sess-1", "Look.", items)
    assert [base64.b64decode(image["data"]) for image in prompt.images] == [b"\x89PNG"]
    words, listed = attachments.split_prompt(prompt.text)
    assert (words, [item["name"] for item in listed]) == ("Look.", ["huge.png"])
    assert [item["name"] for item in prompt.shown] == ["huge.png", "shot.png"]


def test_a_prompt_holds_no_more_than_a_message_could_carry() -> None:
    room = attachments.PromptRoom()
    assert not room.take(attachments.MAX_ATTACHMENT_BYTES + 1)
    taken = [room.take(attachments.MAX_ATTACHMENT_BYTES) for _ in range(10)]
    assert taken == [True] * attachments.MAX_ATTACHMENTS + [False] * 2
