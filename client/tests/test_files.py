"""`session.file`: reading a file an agent named, in pieces, for a preview in an app (A77)."""

from __future__ import annotations

import base64
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from rc_client import files
from rc_client.config import Config, load_config, save_config
from rc_client.daemon import Daemon
from rc_client.errors import RcError
from rc_client.files import find_file, parse_ask, read_piece, what_is

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def config() -> Config:
    return Config(
        gateway_origin="https://rc.example.com",
        device_id="dev-1",
        device_token="secret-token",
        name="mac-studio",
    )


def data_of(piece: dict[str, Any]) -> bytes:
    return base64.b64decode(piece["data"])


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (PNG, ("image", "image/png")),
        (b"\xff\xd8\xff\xe0", ("image", "image/jpeg")),
        (b"GIF89a", ("image", "image/gif")),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", ("image", "image/webp")),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", ("text", None)),
        ("# 标题\n".encode(), ("text", None)),
        (b"\x1b[32mok\x1b[0m\r\n", ("text", None)),
        (b"", ("text", None)),
        (b"%PDF-1.7\n", ("other", None)),
        (b"\x7fELF\x02\x01", ("other", None)),
        (b"PK\x03\x04", ("other", None)),
    ],
)
def test_a_file_is_what_it_begins_with(head: bytes, expected: tuple[str, str | None]) -> None:
    assert what_is(head) == expected


def test_a_short_text_comes_whole(tmp_path: Path) -> None:
    note = tmp_path / "note.md"
    note.write_text("# Notes\n")
    piece = read_piece(note)
    assert data_of(piece) == b"# Notes\n"
    assert piece["kind"] == "text"
    assert piece["size"] == 8
    assert piece["next"] is None
    assert piece["path"] == os.path.realpath(note)
    assert "mime" not in piece


def test_an_empty_file_is_an_empty_text(tmp_path: Path) -> None:
    empty = tmp_path / "empty.txt"
    empty.touch()
    piece = read_piece(empty)
    assert (piece["kind"], piece["data"], piece["next"]) == ("text", "", None)


def test_an_image_comes_in_pieces_that_make_it_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(files, "PIECE_BYTES", 16)
    picture = tmp_path / "shot.png"
    picture.write_bytes(PNG)
    piece = read_piece(picture, 0, None)
    pieces = [piece]
    while piece["next"] is not None:
        piece = read_piece(picture, piece["next"], piece["modified"])
        pieces.append(piece)
    assert len(pieces) > 1
    assert {piece["mime"] for piece in pieces} == {"image/png"}
    assert b"".join(map(data_of, pieces)) == PNG


def test_a_log_is_read_on_while_it_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(files, "PIECE_BYTES", 4)
    log = tmp_path / "run.log"
    log.write_text("one\ntwo\n")
    first = read_piece(log)
    assert (data_of(first), first["next"]) == (b"one\n", 4)
    with log.open("a") as more:
        more.write("three\n")
    second = read_piece(log, first["next"])
    assert (data_of(second), second["size"], second["next"]) == (b"two\n", 14, 8)
    assert data_of(read_piece(log, 12)) == b"e\n"
    assert read_piece(log, 12)["next"] is None


def test_a_file_that_cannot_be_shown_sends_none_of_it(tmp_path: Path) -> None:
    archive = tmp_path / "build.zip"
    archive.write_bytes(b"PK\x03\x04rest")
    piece = read_piece(archive)
    assert piece["kind"] == "other"
    assert piece["size"] == 8
    assert "data" not in piece


def test_a_file_rewritten_between_two_pieces_is_a_conflict(tmp_path: Path) -> None:
    log = tmp_path / "run.log"
    log.write_text("one")
    first = read_piece(log)
    os.utime(log, ns=(0, 0))
    with pytest.raises(RcError) as caught:
        read_piece(log, 0, first["modified"])
    assert caught.value.code == "conflict"


def test_what_is_not_a_file_is_not_found(tmp_path: Path) -> None:
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    for path in (tmp_path, pipe, tmp_path / "missing", tmp_path / "missing" / "deeper"):
        with pytest.raises(RcError) as caught:
            read_piece(path)
        assert caught.value.code == "not_found"


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"path": "  "},
        {"path": 7},
        {"path": "a\0b"},
        {"path": "a" * 5000},
        {"path": "a", "offset": -1},
        {"path": "a", "offset": True},
        {"path": "a", "modified": "now"},
    ],
)
def test_a_malformed_ask_is_refused(params: dict[str, Any]) -> None:
    with pytest.raises(RcError) as caught:
        parse_ask(params)
    assert caught.value.code == "bad_request"


async def test_a_path_is_found_from_the_sessions_folder(tmp_path: Path) -> None:
    inside = tmp_path / "docs" / "plan.md"
    inside.parent.mkdir()
    inside.touch()
    assert await find_file("docs/plan.md", str(tmp_path)) == inside
    assert await find_file(str(inside), "/elsewhere") == inside
    assert await find_file("~/plan.md", str(tmp_path)) == Path.home() / "plan.md"


async def test_the_end_of_a_path_finds_the_one_file_of_the_repository(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    shot = tmp_path / "web" / "shots" / "chat [zh].png"
    shot.parent.mkdir(parents=True)
    shot.touch()
    work = tmp_path / "gateway"
    work.mkdir()
    found = await find_file("shots/chat [zh].png", str(work))
    assert os.path.realpath(found) == os.path.realpath(shot)

    (tmp_path / "other" / "shots").mkdir(parents=True)
    (tmp_path / "other" / "shots" / "chat [zh].png").touch()
    with pytest.raises(RcError) as caught:
        await find_file("shots/chat [zh].png", str(work))
    assert caught.value.code == "not_found"


async def test_an_ignored_file_is_found_only_where_it_is(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("out/\n")
    made = tmp_path / "out" / "report.txt"
    made.parent.mkdir()
    made.touch()
    assert await find_file("out/report.txt", str(tmp_path)) == made
    assert await find_file("report.txt", str(tmp_path)) == tmp_path / "report.txt"


def test_showing_files_is_on_unless_the_configuration_says_no() -> None:
    path = save_config(config())
    assert load_config().files.enabled is True
    path.write_text(path.read_text().replace("[files]\nenabled = true", "[files]\nenabled = false"))
    assert load_config().files.enabled is False
    assert load_config().terminal.enabled is True


async def test_a_device_that_shows_no_files_says_so_and_refuses() -> None:
    chosen = config()
    chosen.files.enabled = False
    daemon = Daemon(chosen)
    try:
        assert (await daemon._hello())["files"] is False
        with pytest.raises(RcError) as caught:
            await daemon._session_file({"session_id": "s", "path": "a"})
    finally:
        daemon.registry.close()
    assert caught.value.code == "unsupported"
