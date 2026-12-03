"""The Antigravity account's email, from the sign-in lines of `agy`'s own logs (A68, 4.2)."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

import pytest

from rc_client.agents.antigravity import account_email, plugin, service
from rc_client.agents.antigravity.account_email import TAIL_BYTES, AccountEmail
from rc_client.agents.registry import DetectContext
from tests.agy_helpers import Peer, fake_agy

QUOTA = DetectContext(limits=True)
ME = "someone@example.com"
OTHER = "other.person+cli@example.org"
NOW = 1_800_000_000.0


def oauth(email: str) -> str:
    return f"I1203 10:00:00.1 server_oauth.go:120] OAuth: authenticated successfully as {email}\n"


def applied(email: str) -> str:
    return f"I1203 10:00:00.2 server_oauth.go:88] applyAuthResult: email={email}\n"


def noise(lines: int = 3) -> str:
    return "".join(f"I1203 10:00:01.{n} server.go:42] serving request {n}\n" for n in range(lines))


def write_log(name: str, text: str, age: float = 0.0) -> Path:
    """A log in `agy`'s folder, `age` seconds older than the newest."""
    folder = account_email.log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    os.utime(path, (NOW - age, NOW - age))
    return path


@pytest.fixture
def tails(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The logs read, in order."""
    read: list[str] = []
    original = account_email._tail

    def counted(path: str, size: int) -> str:
        read.append(Path(path).name)
        return original(path, size)

    monkeypatch.setattr(account_email, "_tail", counted)
    return read


@pytest.fixture
def agy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, Peer]:
    binary, peer = fake_agy(tmp_path)
    monkeypatch.setenv("RC_ANTIGRAVITY_BIN", binary)
    return binary, peer


def test_the_newest_log_with_a_sign_in_line_names_the_email(tails: list[str]) -> None:
    write_log("cli-20261201_090000.log", noise() + oauth(OTHER), age=300)
    write_log("acp-server-20261202_090000-4242.log", noise() + applied(ME) + noise(), age=200)
    write_log("acp-server-20261203_090000-4343.log", noise(), age=100)
    write_log("notes.txt", oauth(OTHER), age=0)
    assert AccountEmail().read() == ME
    # Newest first, and no further than the first log that has a sign-in line.
    assert tails == ["acp-server-20261203_090000-4343.log", "acp-server-20261202_090000-4242.log"]


@pytest.mark.parametrize(
    ("lines", "email"),
    [
        (oauth(OTHER) + noise() + applied(ME), ME),
        (applied(ME) + noise() + oauth(OTHER), OTHER),
    ],
)
def test_the_last_sign_in_line_of_a_log_wins(lines: str, email: str) -> None:
    write_log("cli-20261203_090000.log", lines)
    assert AccountEmail().read() == email


@pytest.mark.parametrize(
    "written", ["not-an-email", "someone@", "@example.com", "a@b", "someone@example.com​"]
)
def test_a_last_line_of_another_shape_names_no_email(written: str) -> None:
    write_log("cli-20261201_090000.log", oauth(OTHER), age=100)
    write_log("cli-20261203_090000.log", oauth(ME) + applied(written))
    assert AccountEmail().read() is None


def test_only_the_newest_five_logs_are_looked_at() -> None:
    write_log("cli-20261101_090000.log", oauth(ME), age=1000)
    for n in range(account_email.NEWEST):
        write_log(f"acp-server-20261203_09000{n}-1.log", noise(), age=n)
    assert AccountEmail().read() is None


def test_a_log_is_read_again_only_once_it_changed(tails: list[str]) -> None:
    write_log("cli-20261202_090000.log", oauth(ME), age=100)
    reader = AccountEmail()
    assert reader.read() == ME
    assert reader.read() == ME
    assert tails == ["cli-20261202_090000.log"]

    # A new log after a restart of `agy`, signed in as somebody else.
    write_log("cli-20261203_090000.log", noise() + oauth(OTHER))
    assert reader.read() == OTHER
    assert tails == ["cli-20261202_090000.log", "cli-20261203_090000.log"]

    # The newest log grows, and is read again.
    path = account_email.log_dir() / "cli-20261203_090000.log"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(applied(ME))
    os.utime(path, (NOW + 1, NOW + 1))
    assert reader.read() == ME
    assert tails[-1] == "cli-20261203_090000.log" and len(tails) == 3


def test_a_missing_folder_names_no_email() -> None:
    assert not account_email.log_dir().exists()
    assert AccountEmail().read() is None


def test_only_the_end_of_an_oversized_log_is_read() -> None:
    filler = noise(1) * (TAIL_BYTES // len(noise(1)) + 10)
    write_log("cli-20261202_090000.log", oauth(OTHER) + filler, age=100)
    write_log("cli-20261203_090000.log", oauth(OTHER) + filler + applied(ME))
    reader = AccountEmail()
    assert reader.read() == ME
    # The newest log's only line was beyond the end that is read; the older one is looked at.
    write_log("cli-20261203_090000.log", oauth(ME) + filler)
    write_log("cli-20261202_090000.log", applied(OTHER), age=100)
    assert reader.read() == OTHER


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode")
def test_a_log_that_cannot_be_read_names_no_email() -> None:
    path = write_log("cli-20261203_090000.log", oauth(ME))
    path.chmod(0)
    try:
        assert AccountEmail().read() is None
    finally:
        path.chmod(0o600)


async def test_a_device_agents_reply_carries_the_email_and_the_device_never_logs_it(
    agy: tuple[str, Peer], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    write_log("acp-server-20261203_090000-4242.log", noise() + applied(ME))
    info = await plugin.detect(QUOTA)
    assert info.accounts is not None and len(info.accounts) == 1
    found = info.accounts[0].to_dict()
    assert found["email"] == ME
    assert (found["provider"], found["method"]) == ("google", "account")
    assert "plan" not in found and len(found["limits"]) == 4
    said = [(record.getMessage(), getattr(record, "context", {})) for record in caplog.records]
    assert any("names the Antigravity account's email" in message for message, _ in said)
    assert ME not in repr(said) and "example.com" not in repr(said)
    # `hello` and `agents.updated` carry no account, so nothing is read for them.
    assert (await plugin.detect(DetectContext())).accounts is None


async def test_nothing_is_read_while_nobody_is_signed_in(
    agy: tuple[str, Peer], monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[str] = []
    monkeypatch.setattr(AccountEmail, "read", lambda self: reads.append("read"))
    write_log("cli-20261203_090000.log", oauth(ME))
    plugin.SERVICE.lister.signed_out = True
    assert (await plugin.detect(QUOTA)).accounts == []
    assert reads == []


@pytest.mark.parametrize("trouble", ["fails", "slow"])
async def test_logs_that_fail_or_are_slow_never_cost_the_limits(
    agy: tuple[str, Peer], monkeypatch: pytest.MonkeyPatch, trouble: str
) -> None:
    def broken(self: AccountEmail) -> Any:
        if trouble == "slow":
            time.sleep(0.5)
            return ME
        raise RuntimeError("a log of another kind")

    monkeypatch.setattr(AccountEmail, "read", broken)
    monkeypatch.setattr(service, "EMAIL_TIMEOUT", 0.05)
    info = await plugin.detect(QUOTA)
    assert info.accounts is not None
    found = info.accounts[0].to_dict()
    assert "email" not in found and len(found["limits"]) == 4
