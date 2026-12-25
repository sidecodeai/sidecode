"""A74: a project is a folder, and holds the sessions that work in it or below it."""

from __future__ import annotations

import pytest

from rc_gateway.summaries.folders import folder_of


@pytest.mark.parametrize(
    ("folder", "path"),
    [
        ("/a/b", "/a/b"),
        ("/a/b", "/a/b/c/d"),
        ("/a/b/", "/a/b"),
        ("/a/b", "/a/b/"),
        ("/a//b", "/a/b/c"),
        ("/", "/a"),
        ("C:\\Users\\me\\Shop", "c:\\users\\ME\\shop\\api"),
        ("C:/Users/me/shop/", "C:\\Users\\me\\Shop"),
        ("\\\\nas\\work", "\\\\NAS\\Work\\shop"),
    ],
)
def test_a_folder_holds_itself_and_what_lies_below_it(folder: str, path: str) -> None:
    assert folder_of(folder).holds(folder_of(path))


@pytest.mark.parametrize(
    ("folder", "path"),
    [
        ("/a/b", "/a/bc"),
        ("/a/b/c", "/a/b"),
        ("/a/b", "/x/a/b"),
        ("/a/b", "/A/b"),
        ("/a/b", "a/b"),
        ("a/b", "/a/b"),
        ("/", "C:\\Users"),
        ("C:\\Users\\me", "D:\\Users\\me"),
        ("C:\\work", "C:\\workshop"),
        # On a computer that is not Windows a backslash is a character of a name.
        ("/a", "/a\\b"),
    ],
)
def test_a_folder_holds_nothing_beside_or_above_it(folder: str, path: str) -> None:
    assert not folder_of(folder).holds(folder_of(path))


def test_two_spellings_of_a_folder_are_one_project() -> None:
    assert folder_of("/a/b/") == folder_of("/a//b")
    assert folder_of("C:\\Work\\Shop\\") == folder_of("c:/work/shop")
