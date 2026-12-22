"""Which processes of this machine are Claude Code, by their command lines alone.

The CLI's is not the only one with its name on it: what somebody started it from, `npx` or a script
of theirs, runs on above it for as long as it lives, and Claude Code starts processes of its own
that nobody sits at.
"""

from __future__ import annotations

import pytest

from rc_client.agents.claude import holders
from rc_client.procscan import Proc
from tests.test_live_records import PID, SESSION, claude, fake_processes, record, write


def process(command: str) -> Proc:
    return Proc(pid=PID, ppid=1, start="s", command=command)


@pytest.mark.parametrize(
    "command",
    [
        "claude",
        "claude-code",
        "/Users/me/.local/bin/claude --resume abc",
        "node /opt/homebrew/bin/claude",
        "/usr/local/bin/node --no-warnings /opt/claude-code/cli.js",
        # An interpreter goes by more names than one.
        "nodejs /usr/lib/node_modules/@anthropic-ai/claude-code/cli.js",
        "node22 /opt/claude-code/cli.js",
        "/opt/node/bin/node-22 /opt/claude-code/cli.js",
        "bun run node_modules/.bin/claude",
        "deno run /opt/claude-code/cli.js",
        # `ps` does not say where a path with spaces in it ends. Linux does.
        "/Users/me/My Programs/bin/claude -c",
        "/home/me/my programs/claude\0-c",
    ],
)
def test_claude_code_is_known_by_the_program_that_runs(command: str) -> None:
    assert holders.runs_claude(process(command))


@pytest.mark.parametrize(
    "command",
    [
        "npm exec @anthropic-ai/claude-code",
        "bun x @anthropic-ai/claude-code",
        "bunx claude",
        "/bin/bash /Users/me/bin/claude --resume abc",
        # A script of theirs that was run by where it is from here.
        "/bin/bash ./claude",
        "/bin/sh bin/claude --resume abc",
        "/bin/zsh -c claude",
        "tmux new claude",
        "screen -S claude",
        "caffeinate -i claude",
        "ssh claude",
        "/usr/bin/vim /work/claude",
    ],
)
def test_a_program_with_claude_code_among_its_arguments_is_another_one(command: str) -> None:
    assert not holders.runs_claude(process(command))


async def test_what_a_cli_was_started_from_is_in_no_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It was paired with the one other session of the directory, whose Close then ended it, and
    with it the CLI in the session that one works in."""
    write(PID, record())
    npx = claude(PID - 1, "npm exec @anthropic-ai/claude-code")
    fake_processes(monkeypatch, [npx, claude(PID, "claude")])
    scan = await holders.scan_holders()
    found = scan.assign([holders.SessionRef(name, cwd="/repo") for name in (SESSION, "older-1")])
    assert {name: holder.pid for name, holder in found.items()} == {SESSION: PID}


@pytest.mark.parametrize(
    "command",
    [
        "claude bg-spare --bg-spare /tmp/x.sock",
        "/Users/me/My Programs/bin/claude daemon run --socket /tmp/x",
        "node /opt/claude-code/cli.js mcp serve",
    ],
)
def test_the_word_after_the_program_names_a_process_nobody_sits_at(command: str) -> None:
    assert holders.runs_claude(process(command))
    assert not holders.looks_like_claude(process(command))


@pytest.mark.parametrize(
    "command",
    [
        "claude fix the mcp server",
        "claude --resume abc restart the daemon please",
        "/Users/me/My Programs/bin/claude explain app-server",
        "node /opt/claude-code/cli.js look at the daemon",
    ],
)
def test_a_cli_started_with_a_prompt_about_one_is_a_cli_all_the_same(command: str) -> None:
    """`ps` gives the words of a quoted prompt one by one, like arguments."""
    assert holders.looks_like_claude(process(command))
