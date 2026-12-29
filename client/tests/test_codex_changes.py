"""What a Codex patch does to each file, on its step and on the request to apply it.

The changes are worded as Codex words them (`format_file_change_diff` in its app server's protocol,
0.153 to 0.180): an updated file as a diff without names, an added or a deleted one as its content.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.codex.translate import CodexTranslator
from tests import test_codex_daemon_sessions as daemon_tests
from tests.helpers import event_validator
from tests.test_codex_approvals import build as codex_runner
from tests.test_codex_approvals import resolve

FILE_CHANGE = "item/fileChange/requestApproval"
HUNK = "@@ -1,2 +1,2 @@\n import os\n-a = 1\n+a = 2\n"
# The names of a file that is new, and of one that goes: on one side there is none.
NEW = "--- /dev/null\n+++ b/a.md\n"
GONE = "--- a/a.md\n+++ /dev/null\n"

daemon = daemon_tests.harness


def live(path: str, kind: str, diff: str) -> dict[str, Any]:
    return {"path": path, "kind": {"type": kind}, "diff": diff}


def patch(*changes: dict[str, Any]) -> dict[str, Any]:
    return {"type": "fileChange", "id": "fc-1", "status": "inProgress", "changes": list(changes)}


SEVERAL = patch(
    live("/repo/src/app.py", "update", HUNK),
    live("/repo/src/new.py", "add", "x = 1\ny = 2\n"),
    live("/etc/old.conf", "delete", "keep = no\n"),
)


def step(item: dict[str, Any], cwd: str | None = "/repo") -> dict[str, Any]:
    [emit] = CodexTranslator(cwd).item(item, False)
    return emit.fields


# ------------------------------------------------------------------ one file


@pytest.mark.parametrize(
    ("kind", "diff", "drawn", "counts"),
    [
        ("update", HUNK, HUNK, (1, 1)),
        ("add", "a\n\nb\n", NEW + "@@ -0,0 +1,3 @@\n+a\n+\n+b\n", (3, 0)),
        ("delete", "a\nb", GONE + "@@ -1,2 +0,0 @@\n-a\n-b\n", (0, 2)),
        # An empty one has nothing but its names to say what happens to it.
        ("add", "", NEW + "@@ -0,0 +0,0 @@\n", (0, 0)),
        ("delete", "", GONE + "@@ -0,0 +0,0 @@\n", (0, 0)),
        # Lines with signs of their own, the head of a page and a rule in it for one.
        (
            "delete",
            "---\ntitle: a\n---\n",
            GONE + "@@ -1,3 +0,0 @@\n----\n-title: a\n----\n",
            (0, 3),
        ),
        ("add", "++i;\n", NEW + "@@ -0,0 +1,1 @@\n+++i;\n", (1, 0)),
        (
            "update",
            "@@ -1,2 +1,1 @@\n--- old\n select 1\n",
            "@@ -1,2 +1,1 @@\n--- old\n select 1\n",
            (0, 1),
        ),
        # A form feed ends a page, not a line.
        ("add", "a\x0cb\n", NEW + "@@ -0,0 +1,1 @@\n+a\x0cb\n", (1, 0)),
    ],
)
def test_one_file_shows_every_changed_line_with_its_sign(
    kind: str, diff: str, drawn: str, counts: tuple[int, int]
) -> None:
    """Its names stand above them only where they say that the file is new, or goes."""
    fields = step(patch(live("/repo/a.md", kind, diff)))
    added, deleted = counts
    assert fields["title"] == "/repo/a.md"
    assert fields["diff"] == {
        "path": "/repo/a.md",
        "additions": added,
        "deletions": deleted,
        "patch": drawn,
    }


def test_a_stored_patch_reads_as_the_live_one_did() -> None:
    """A rollout has the files by path, and the content of a whole one under a name of its own."""
    stored = {
        "type": "FileChange",
        "id": "fc-1",
        "status": "completed",
        "changes": {
            "/repo/src/app.py": {"type": "update", "unified_diff": HUNK, "move_path": None},
            "/repo/src/new.py": {"type": "add", "content": "x = 1\ny = 2\n"},
            "/etc/old.conf": {"type": "delete", "content": "keep = no\n"},
        },
    }
    for field in ("title", "diff", "summary"):
        assert step(stored)[field] == step(SEVERAL)[field]


@pytest.mark.parametrize("lines", [HUNK, ""], ids=["changed as well", "only moved"])
def test_a_stored_move_says_where_to_as_the_live_one_did(lines: str) -> None:
    """Codex ends the live diff with it, and stores it beside the diff."""
    diff = f"{lines}\n\nMoved to: /repo/new.py"
    kind = {"type": "update", "move_path": "/repo/new.py"}
    stored = {
        "type": "FileChange",
        "id": "fc-1",
        "status": "completed",
        "changes": {"/repo/old.py": {"unified_diff": lines, **kind}},
    }
    moved = patch({"path": "/repo/old.py", "kind": kind, "diff": diff})
    assert step(moved)["diff"]["patch"] == diff
    assert step(stored)["diff"] == step(moved)["diff"]


# ------------------------------------------------------------- several files


def test_each_of_several_files_stands_under_its_own_names() -> None:
    fields = step(SEVERAL)
    assert fields["title"] == "/repo/src/app.py +2 more"
    assert fields["summary"] == "3 files"
    assert fields["diff"] == {
        "path": "/repo/src/app.py",
        # The names are no lines of the change.
        "additions": 3,
        "deletions": 2,
        "patch": (
            "--- a/src/app.py\n+++ b/src/app.py\n"
            "@@ -1,2 +1,2 @@\n import os\n-a = 1\n+a = 2\n"
            "--- /dev/null\n+++ b/src/new.py\n"
            "@@ -0,0 +1,2 @@\n+x = 1\n+y = 2\n"
            "--- a//etc/old.conf\n+++ /dev/null\n"
            "@@ -1,1 +0,0 @@\n-keep = no\n"
        ),
    }


def test_a_file_without_lines_still_has_a_hunk_under_its_names() -> None:
    """By it an app tells two names from two lines that begin with dashes and pluses."""
    moved = "\n\nMoved to: /repo/new.py"
    fields = step(
        patch(
            live("/repo/__init__.py", "add", ""),
            live("/repo/old.py", "update", moved),
            live("/repo/last.py", "add", "no newline at its end"),
        )
    )
    assert fields["diff"]["patch"] == (
        "--- /dev/null\n+++ b/__init__.py\n@@ -0,0 +0,0 @@\n"
        "--- a/old.py\n+++ b/old.py\n@@ -0,0 +0,0 @@\n"
        f"{moved}\n"
        "--- /dev/null\n+++ b/last.py\n@@ -0,0 +1,1 @@\n+no newline at its end\n"
    )
    assert (fields["diff"]["additions"], fields["diff"]["deletions"]) == (1, 0)


# ----------------------------------------------------- the request to apply it


async def codex_asks(tmp_path: Path, item: dict[str, Any]) -> list[dict[str, Any]]:
    """What the apps are shown when a Codex process of the device's own asks to apply a patch."""
    runner, recorder, registry = codex_runner(tmp_path)
    runner._translator.item(item, False)
    asking = asyncio.create_task(runner._on_request(FILE_CHANGE, {"itemId": item["id"]}))
    await resolve(runner, "accept")
    await asking
    registry.close()
    return recorder.events("approval")


async def daemon_asks(harness: daemon_tests.Harness, item: dict[str, Any]) -> list[dict[str, Any]]:
    """What the apps are shown when the shared daemon asks to."""
    thread = {"threadId": daemon_tests.THREAD, "turnId": "turn-1"}
    await daemon_tests.started(harness, loaded=[daemon_tests.THREAD])
    await harness.daemon.notify("item/started", {**thread, "item": item})
    await harness.daemon.ask(11, FILE_CHANGE, {**thread, "itemId": item["id"]})
    await daemon_tests.settle(lambda: harness.events("approval"))
    request_id = harness.events("approval")[0]["request_id"]
    await harness.hub.approve(
        {"session_id": daemon_tests.THREAD, "request_id": request_id, "option_id": "allow"}
    )
    await daemon_tests.settle(lambda: len(harness.events("approval")) > 1)
    return harness.events("approval")


@pytest.mark.parametrize(
    "item", [SEVERAL, patch(live("/repo/src/new.py", "add", "x = 1\n"))], ids=["several", "one"]
)
async def test_the_request_to_apply_a_patch_is_titled_and_drawn_as_its_step(
    tmp_path: Path, daemon: daemon_tests.Harness, item: dict[str, Any]
) -> None:
    validator = event_validator()
    own = tmp_path / "own"
    for cwd, cards in (
        (str(own), await codex_asks(own, item)),
        ("/repo", await daemon_asks(daemon, item)),
    ):
        wanted = step(item, cwd)
        assert [card["status"] for card in cards] == ["pending", "resolved"]
        for card in cards:
            validator.validate(card)
            assert (card["title"], card["diff"]) == (wanted["title"], wanted["diff"])
