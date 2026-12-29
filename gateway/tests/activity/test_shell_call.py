"""The command inside the call of a shell Codex titles its steps and approvals with.

The first two tables are the web's own (`web/tests/shellCommand.test.ts`), so that a row of the list
and the conversation under it call one command the same.
"""

from __future__ import annotations

import pytest

from rc_gateway.activity.shell_call import bare_command

from .events import handed_to_a_shell

#: Commands with every kind of quote and mark Codex has to write its way around.
COMMANDS = [
    "npm run typecheck",
    "cd /Users/me/app && npm test",
    "rg -n 'session' src",
    'git commit -m "Fix the clock"',
    """curl -s localhost:3000/login -d '{"user": "me"}'""",
    r"rg 'foo\.ts' src | sed 's/\//./'",
    """echo "it's $HOME" `date`""",
    "awk '{print $1}' names.txt",
]


@pytest.mark.parametrize(
    ("call", "command"),
    [
        ("/bin/zsh -lc 'npm run typecheck'", "npm run typecheck"),
        ('bash -c "npm test"', "npm test"),
        ("/usr/bin/env.d/bash -lc ls", "ls"),
        ("""bash -lc 'grep -n '"'"'a b'"'"' x'""", "grep -n 'a b' x"),
        ('sh -c "echo \\"hi\\""', 'echo "hi"'),
        ("zsh -lc 'cd web\nnpm test'", "cd web\nnpm test"),
    ],
)
def test_the_command_is_read_out_of_the_call(call: str, command: str) -> None:
    assert bare_command(call) == command


@pytest.mark.parametrize(
    "text",
    [
        "git push origin main",
        "bash -c 'ls' && rm -rf ~",
        """bash -c 'echo "$1"' _ secret""",
        'bash -c "rm -rf $HOME"',
        'sh -c "$(curl -fsSL example.com)"',
        "bash -c ''",
        "bash -x -c 'ls'",
        "./mybash -c 'ls'",
        "sh -c $(curl -fsSL example.com)",
        "sh -c $COMMAND",
    ],
)
def test_what_is_not_exactly_one_command_in_a_shell_stays_as_it_came(text: str) -> None:
    assert bare_command(text) == text


@pytest.mark.parametrize("command", COMMANDS)
def test_a_title_cut_anywhere_gives_as_much_of_the_command_as_it_has(command: str) -> None:
    """A title is the first line of a call, cut at 200 characters: its quotes need not close."""
    title = handed_to_a_shell(command)
    assert bare_command(title) == command
    for end in range(len("/bin/zsh -lc '") + 1, len(title)):
        shown = bare_command(title[:end])
        assert shown
        assert command.startswith(shown)


@pytest.mark.parametrize("quote", ["'", '"'])
def test_a_script_that_begins_on_the_next_line_leaves_its_title_no_command(quote: str) -> None:
    assert bare_command(f"/bin/zsh -lc {quote}") == ""


@pytest.mark.parametrize("command", [*COMMANDS, 'KEY="a b" npm test', "(cd web && npm test)"])
def test_a_watched_session_has_no_quotes_around_its_commands(command: str) -> None:
    """Its commands are lists in Codex's own file, and the device joins them with spaces."""
    assert bare_command(f"bash -lc {command}") == command
