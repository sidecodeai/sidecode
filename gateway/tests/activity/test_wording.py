"""What the line says of a call, a reply, a reason or an error, and what it leaves out."""

from __future__ import annotations

import pytest

from rc_gateway.activity.masking import MASK
from rc_gateway.activity.wording import MAX_CHARS, plain_text, reply_text, step_text


@pytest.mark.parametrize(
    ("tool_kind", "title", "text"),
    [
        ("shell", "uv run pytest tests/test_auth.py", "uv run pytest tests/test_auth.py"),
        ("shell", "cd /home/me/app && npm test", "npm test"),
        ("shell", 'cd "/home/me/my app" && cd web; npm test', "npm test"),
        ("shell", "cd /home/me/app", "cd /home/me/app"),
        ("shell", "make\nrm -rf build", "make"),
        ("shell", "\n\n  make   all  ", "make all"),
        ("shell", "pytest \\\n  -k refresh", "pytest"),
        ("shell", "/bin/zsh -lc 'npm run typecheck'", "npm run typecheck"),
        ("shell", "/bin/zsh -lc 'cd /home/me/app && npm test'", "npm test"),
        ("shell", """bash -lc "cd '/my app' && rg \\"it's\\" src\"""", """rg "it's" src"""),
        ("shell", "/bin/zsh -lc cd /home/me/app && npm test", "npm test"),
        ("shell", "/bin/zsh -lc 'python - <<PY\nprint(1)\nPY'", "python - <<PY"),
        ("shell", "/bin/zsh -lc 'cd web && \\\n  npm test'", "cd web &&"),
        ("shell", "/bin/zsh -lc '\nset -e\nmake'", ""),
        ("read", "/home/me/app/src/auth/tokens.py", "tokens.py"),
        ("edit", "src/App.tsx +3 more", "App.tsx +3 more"),
        ("write", "docs/ +12 more", "docs +12 more"),
        ("read", "config/API_KEY=abc +2 more", f"API_KEY={MASK} +2 more"),
        ("read", "4 files in tests/ and auth/", "4 files in tests/ and auth/"),
        ("read", "/home/me/ notes.txt", "notes.txt"),
        ("write", "docs/", "docs"),
        ("write", "/", "/"),
        ("search", "REFRESH_WINDOW in src/app/auth", "REFRESH_WINDOW in auth"),
        ("search", "words in a sentence", "words in a sentence"),
        ("web", "https://docs.example.com/time/clocks?q=1#top", "docs.example.com"),
        ("web", "monotonic clock drift", "monotonic clock drift"),
        ("shell", "curl http://localhost:3000/api/health", "curl localhost:3000"),
        ("shell", "open file:///home/me/report/index.html", "open index.html"),
        ("mcp", "tracker: create issue", "tracker: create issue"),
        ("subagent", "Audit every call to the clock", "Audit every call to the clock"),
        ("other", "", ""),
        ("other", " \n\t\n", ""),
    ],
)
def test_a_step_says_what_it_acts_on(tool_kind: str, title: str, text: str) -> None:
    assert step_text(tool_kind, title) == text


@pytest.mark.parametrize(
    ("reply", "text"),
    [
        ("Done. All 96 tests pass.", "Done. All 96 tests pass."),
        ("\n\n## Summary\n\n- one", "Summary"),
        ("**Fixed** the *flaky* test in `tests/test_auth.py`.", None),
        ("See [the notes](https://example.com/notes).", "See the notes."),
        ("![a chart](chart.png) shows it", "a chart shows it"),
        ("> quoted", "quoted"),
        ("- [x] Updated the docs", "Updated the docs"),
        ("1. First, the clock", "First, the clock"),
        ("```py\nx = 1\n```\n\nThat is the fix.", "That is the fix."),
        ("| a | b |\n|---|---|\n| 1 | 2 |\n\nTwo columns.", "Two columns."),
        ("---\n\nAfter the rule", "After the rule"),
        ("a * b * c", "a * b * c"),
        ("snake_case and __init__.py stay", "snake_case and __init__.py stay"),
        ("__two words__ do not", "two words do not"),
        ("Matches `**kwargs` and `*.ts`", "Matches **kwargs and *.ts"),
        (r"an escaped \*star\*", "an escaped *star*"),
        ("登录偶发失败的原因找到了。", "登录偶发失败的原因找到了。"),
        ("见 https://example.com/notes。下一步是发布。", "见 example.com。下一步是发布。"),
        ("```\nonly code\n```", ""),
        ("---", ""),
        ("", ""),
    ],
)
def test_a_reply_says_the_first_line_that_says_something(reply: str, text: str | None) -> None:
    assert reply_text(reply) == (
        "Fixed the flaky test in tests/test_auth.py." if text is None else text
    )


def test_a_reason_a_question_and_an_error_keep_their_own_marks() -> None:
    assert plain_text("Delete *.tmp in `build`?\nIt frees 2 GB.") == "Delete *.tmp in `build`?"


def test_a_line_is_never_longer_than_an_app_is_promised() -> None:
    for text in ("word " * 5000, "x" * 5000, "长" * 5000, "a/" * 5000, "https://" + "a." * 3000):
        for line in (
            plain_text(text),
            reply_text(text),
            *(step_text(kind, text) for kind in ("shell", "read", "search", "web")),
        ):
            assert 0 < len(line) <= MAX_CHARS
    assert plain_text("x" * MAX_CHARS) == "x" * MAX_CHARS
    assert plain_text("x" * (MAX_CHARS + 1)) == "x" * (MAX_CHARS - 1) + "…"


def test_a_long_name_gives_way_and_the_count_of_the_others_stays_whole() -> None:
    for length in (MAX_CHARS, 3000):
        line = step_text("edit", f"src/{'x' * length} +12 more")
        assert line == f"{'x' * (MAX_CHARS - len('… +12 more'))}… +12 more"
        assert len(line) == MAX_CHARS
    fits = "x" * (MAX_CHARS - len(" +12 more"))
    assert step_text("edit", f"src/{fits} +12 more") == f"{fits} +12 more"
    # A very long line is cut between two words, and a count has such a place within it.
    for length in range(970, 1010):
        assert step_text("edit", f"{'x' * length}/App.tsx +12 more") == "App.tsx +12 more"


def test_nothing_that_moves_or_hides_the_text_around_it_stays() -> None:
    assert plain_text("\x1b[31mred\x1b[0m \u202eevil\u202c \u200bdone\x07") == "red evil done"
    assert "\n" not in plain_text("one\r\ntwo")
    assert plain_text("one\u2028two") == "one"


def test_an_address_with_a_password_leaves_its_host() -> None:
    assert step_text("shell", "git clone https://me:pw@git.example.com/app.git") == (
        "git clone git.example.com"
    )
    assert step_text("shell", "psql postgres://app:p@ss/w0rd@db.internal:5432/app") == (
        "psql db.internal:5432"
    )


def test_a_command_is_masked_where_it_names_a_secret_and_nowhere_else() -> None:
    assert step_text("shell", "cd app && DEPLOY_KEY=abc ./deploy.sh --region eu") == (
        f"DEPLOY_KEY={MASK} ./deploy.sh --region eu"
    )
