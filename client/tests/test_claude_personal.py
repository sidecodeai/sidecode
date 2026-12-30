"""A80: the person's own skills and commands in the Claude Code sessions the device runs."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.claude import adapter, command_lists, initialize, personal, plugin
from rc_client.agents.claude.adapter import ClaudeRunner
from rc_client.agents.claude.commands import offered
from rc_client.agents.claude.home import config_dir
from rc_client.agents.registry import CommandsSpec
from rc_client.config import state_dir
from rc_client.helper_process import Finished
from rc_client.models import Session
from rc_client.registry import Registry
from rc_client.sessions import own_commands
from rc_client.sessions.hub import SessionHub
from tests.test_claude_command_lists import Claude

SOURCES = ["project", "local"]


@pytest.fixture
def mine(claude_config: Path) -> Path:
    """A person with a skill and a command."""
    skill = claude_config / "skills" / "mine" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\ndescription: A skill of the person.\n---\nDo it.")
    (claude_config / "commands").mkdir()
    (claude_config / "commands" / "own.md").write_text("Do the thing.")
    return claude_config


def made() -> Path:
    found = personal.plugin()
    assert found is not None
    return Path(found)


def tree(root: Path) -> dict[str, tuple[int, int]]:
    paths = [root, *root.rglob("*")]
    return {str(path): (path.lstat().st_ino, path.lstat().st_mtime_ns) for path in paths}


# ----------------------------------------------------------------- the folder


def test_it_is_a_manifest_and_a_link_to_each_folder(mine: Path) -> None:
    before = tree(mine)
    folder = made()
    assert folder.parent == state_dir().resolve() / "claude-personal"
    assert stat.S_IMODE(folder.parent.stat().st_mode) == 0o700
    assert sorted(path.name for path in folder.iterdir()) == [
        ".claude-plugin",
        "commands",
        "skills",
    ]
    manifest = json.loads((folder / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == "user"
    for name in ("skills", "commands"):
        assert os.readlink(folder / name) == str(mine / name)
    assert tree(mine) == before


def test_a_person_with_neither_folder_gets_none(claude_config: Path) -> None:
    assert personal.plugin() is None
    claude_config.mkdir()
    (claude_config / "skills").write_text("a file")
    (claude_config / "commands").symlink_to(claude_config / "nowhere")
    assert personal.plugin() is None
    assert not (state_dir() / "claude-personal").exists()


def test_one_that_stands_is_used_as_it_is(mine: Path) -> None:
    folder = made()
    before = tree(folder)
    assert made() == folder
    assert tree(folder) == before


def test_a_folder_that_comes_or_goes_makes_another_and_leaves_the_one_in_use(mine: Path) -> None:
    both = made()
    before = tree(both)
    (mine / "commands").rename(mine / "put-away")
    skills = made()
    assert skills != both
    assert sorted(path.name for path in skills.iterdir()) == [".claude-plugin", "skills"]
    assert tree(both) == before
    (mine / "put-away").rename(mine / "commands")
    assert made() == both


def add_hooks(folder: Path) -> None:
    (folder / "hooks").mkdir()
    (folder / "hooks" / "hooks.json").write_text("{}")


def turn_a_link(folder: Path) -> None:
    (folder / "skills").unlink()
    (folder / "skills").symlink_to("/tmp")


def fill_a_link(folder: Path) -> None:
    (folder / "skills").unlink()
    (folder / "skills").mkdir()


def change_the_manifest(folder: Path) -> None:
    (folder / ".claude-plugin" / "plugin.json").write_text('{"name": "user", "hooks": "/x"}')


def add_beside_the_manifest(folder: Path) -> None:
    (folder / ".claude-plugin" / "marketplace.json").write_text("{}")


def replace_with_a_link(folder: Path) -> None:
    elsewhere = folder.parent.parent / "elsewhere"
    folder.rename(elsewhere)
    folder.symlink_to(elsewhere)


@pytest.mark.parametrize(
    "change",
    [
        add_hooks,
        turn_a_link,
        fill_a_link,
        change_the_manifest,
        add_beside_the_manifest,
        replace_with_a_link,
    ],
)
def test_one_that_was_changed_is_made_anew(change: Any, mine: Path) -> None:
    person_s = tree(mine)
    folder = made()
    change(folder)
    assert made() == folder and not folder.is_symlink()
    assert sorted(path.name for path in folder.iterdir()) == [
        ".claude-plugin",
        "commands",
        "skills",
    ]
    assert os.listdir(folder / ".claude-plugin") == ["plugin.json"]
    assert "hooks" not in (folder / ".claude-plugin" / "plugin.json").read_text()
    assert os.readlink(folder / "skills") == str(mine / "skills")
    assert [path.name for path in folder.parent.iterdir()] == [folder.name]
    assert tree(mine) == person_s, "what a link points to is never taken away with it"


def test_what_a_stopped_device_left_half_made_is_taken_away(mine: Path) -> None:
    folder = made()
    left = folder.parent / ".unfinished-x"
    folder.rename(left)
    assert made() == folder
    assert not left.exists()
    assert (mine / "skills" / "mine" / "SKILL.md").exists()


def test_one_that_cannot_be_made_is_done_without(mine: Path) -> None:
    state_dir().mkdir(parents=True)
    (state_dir() / "claude-personal").write_text("a file")
    assert personal.plugin() is None


def test_folders_the_device_cannot_read_are_handed_over_as_they_are(mine: Path) -> None:
    """What is wrong in them is Claude Code's to pass over, which it does (docs/CLIENT.md)."""
    (mine / "skills").chmod(0)
    try:
        assert os.readlink(made() / "skills") == str(mine / "skills")
    finally:
        (mine / "skills").chmod(0o755)


async def test_a_session_given_the_person_s_settings_has_them_already(mine: Path) -> None:
    assert await personal.plugin_for(["user", "project"]) is None
    assert await personal.plugin_for(SOURCES) == str(made())


def test_the_person_s_folder_is_the_one_claude_code_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    assert config_dir() == tmp_path / ".claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "other"))
    assert config_dir() == tmp_path / "other"


# ---------------------------------------------------------------- the session


class Sdk:
    """Stands in for the SDK's client: what each start was given, and how it ended."""

    def __init__(self, *failures: Exception | None) -> None:
        self.failures = list(failures)
        self.plugins: list[list[Any]] = []
        self.settings: list[Any] = []

    def __call__(self, options: Any) -> Sdk:
        self.plugins.append([entry["path"] for entry in options.plugins])
        self.settings.append(options.setting_sources)
        return self

    async def connect(self) -> None:
        failure = self.failures.pop(0) if self.failures else None
        if failure is not None:
            raise failure

    async def disconnect(self) -> None:
        return None

    async def receive_messages(self) -> Any:
        return
        yield


async def started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sdk: Sdk, sources: list[str] | None = None
) -> None:
    monkeypatch.setattr(adapter, "ClaudeSDKClient", sdk)

    async def publish(frame: dict[str, Any]) -> None:
        return None

    hub = SessionHub(Registry(tmp_path / "state.sqlite3"), publish, "d1", lambda: [])
    session = Session(session_id="s1", device_id="d1", agent="claude", cwd="/repo")
    channel = hub.register_mirrored(session).channel
    runner = ClaudeRunner(channel, binary="/bin/claude", cwd="/repo", setting_sources=sources)
    try:
        await runner.start()
    finally:
        await runner.close()


async def test_a_session_is_started_with_them_and_without_the_settings(
    mine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = Sdk()
    await started(tmp_path, monkeypatch, sdk)
    assert (sdk.plugins, sdk.settings) == ([[str(made())]], [SOURCES])


async def test_a_claude_that_takes_no_such_plugin_is_started_without(
    mine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`disableSideloadFlags` in an organisation's settings: it ends with an error at once."""
    sdk = Sdk(RuntimeError("Command failed with exit code 1"))
    await started(tmp_path, monkeypatch, sdk)
    assert sdk.plugins == [[str(made())], []]


async def test_a_start_that_fails_for_another_reason_still_fails(
    mine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = Sdk(RuntimeError("no such session"), RuntimeError("no such session"))
    with pytest.raises(RuntimeError, match="no such session"):
        await started(tmp_path, monkeypatch, sdk)

    slow = RuntimeError("Control request timeout: initialize")
    slow.__cause__ = TimeoutError()
    sdk = Sdk(slow)
    with pytest.raises(RuntimeError, match="timeout"):
        await started(tmp_path, monkeypatch, sdk)
    assert len(sdk.plugins) == 1, "a minute has gone by, and another would do no better"


# ------------------------------------------------------------------- the list


async def listed(control: Any, **known: Any) -> list[str]:
    session = Session(session_id="s1", device_id="d1", agent="claude", cwd="/repo", control=control)
    spec = CommandsSpec(session, **{"path": "/bin/claude", **known})
    return [command.name for command in await plugin.commands(spec)]


async def test_a_session_with_no_process_is_asked_about_as_it_would_run(
    mine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = Claude()
    monkeypatch.setattr(initialize, "run_helper", cli)

    await listed("none")
    assert cli.argv[cli.argv.index("--plugin-dir") + 1] == str(made())
    await listed("shared")
    assert "--plugin-dir" not in cli.argv, "a terminal's reads the person's settings"
    await listed("none", claude_sources=["user", "project"])
    assert "--plugin-dir" not in cli.argv
    assert len(cli.asked) == 3


async def test_a_claude_that_takes_no_such_plugin_still_lists_its_own(
    mine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Refusing(Claude):
        async def __call__(self, *argv: str, **how: Any) -> Finished:
            told = await super().__call__(*argv, **how)
            return Finished(1, b"") if "--plugin-dir" in argv else told

    cli = Refusing()
    monkeypatch.setattr(initialize, "run_helper", cli)
    assert "mine" in await listed("none")
    assert len(cli.asked) == 2
    assert len(command_lists._kept) == 1


def test_they_are_told_from_the_project_s_and_from_a_plugin_s() -> None:
    skill = {
        "name": "user:mine",
        "description": "(user) A skill of the person.",
        "argumentHint": "",
        "aliases": ["mine"],
    }
    nameless = {"name": "user:own", "description": "(user)  ", "argumentHint": "[what]"}
    project = {"name": "ours", "description": "Ours (project)", "source": "project"}
    review = {"name": "codex:review", "description": "(codex) Run a Codex review"}
    rows = offered([skill, nameless, project, review], in_terminal=False)

    shown = {row.name: (row.group, row.source, row.description) for row in rows}
    assert shown["user:mine"] == ("Personal", "user", "A skill of the person.")
    assert shown["user:own"] == ("Personal", "user", "user:own")
    assert shown["ours"][:2] == ("Skills", "project")
    assert shown["codex:review"] == ("Plugins", None, "Run a Codex review")
    assert rows[0].aliases == ["mine"]
    assert rows[1].aliases == ["own"]
    assert "  user:mine [user]: A skill of the person." in own_commands.skills_text(rows)


def test_a_command_of_the_person_s_is_found_by_the_name_it_has_in_a_terminal() -> None:
    """Claude Code gives a skill that name itself and a command none."""

    def aliases(name: str, *others: dict[str, Any]) -> list[str]:
        [command] = [
            command
            for command in offered([{"name": name}, *others], in_terminal=False)
            if command.name == name
        ]
        return command.aliases

    assert aliases("user:go") == ["go"]
    assert aliases("user:ccg:go") == ["ccg:go"], "one in a folder"
    assert aliases("user:ccg:git:go") == ["ccg:git:go"], "and in a folder of a folder"

    assert aliases("user:go", {"name": "go", "source": "project"}) == []
    assert aliases("user:go", {"name": "ours", "source": "project", "aliases": ["go"]}) == []
    assert aliases("user:compact", {"name": "compact", "builtin": True}) == []
    # A command that is not offered has its name all the same, and so has its other one.
    assert aliases("user:config", {"name": "config", "builtin": True}) == []
    assert (
        aliases("user:settings", {"name": "config", "builtin": True, "aliases": ["settings"]}) == []
    )
    assert aliases("user:login") == [], "which Claude Code names in a terminal alone"
    assert aliases("user:model") == [], "which is the app's own"
    assert aliases("codex:review") == [], "a plugin's has no other name"
