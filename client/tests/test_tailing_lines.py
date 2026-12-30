"""Reading a file line by line without holding an endless one in memory."""

from __future__ import annotations

from pathlib import Path

import pytest

from rc_client import tailing


@pytest.mark.parametrize("size", [9, 10, 11, 20, 25])
def test_a_long_line_is_cut_and_the_next_begins_where_it_stands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    monkeypatch.setattr(tailing, "LONGEST_ROW", 10)
    path = tmp_path / "rows"
    content = b"a" * size + b"\n" + b"next\n" + b"b" * size
    path.write_bytes(content)
    with path.open("rb") as handle:
        read = list(tailing.lines(handle))
    long = b"a" * size + b"\n"
    assert read == [(0, long[:10]), (size + 1, b"next\n"), (size + 6, b"b" * min(size, 10))]
