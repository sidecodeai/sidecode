"""The bridge names the background job its environment does, and the daemon hears it (A72).

Claude Code gives every session it runs in the background `CLAUDE_JOB_DIR`, the folder of its job.
Where a record's start time cannot be checked, which is Linux, the name of that folder is what
tells the daemon which record is the session's own.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from rc_client.channel import bridge as bridge_module
from rc_client.channel import paths, wire
from rc_client.channel.link import DaemonLink
from rc_client.sessions.attach import Attachment, AttachServer
from tests.test_attach_channel import RecordingSink, _until, short_dir
from tests.test_channel_readiness import INITIALIZE

__all__ = ["short_dir"]

JOB = "743c8df2"


async def heard(sink: RecordingSink) -> Attachment:
    await asyncio.wait_for(_until(lambda: bool(sink.registered)), timeout=10)
    return sink.registered[0]


@pytest.mark.parametrize(
    ("folder", "job_id"),
    [
        (f"/home/dev/.claude/jobs/{JOB}", JOB),
        (f"/home/dev/.claude/jobs/{JOB}/", JOB),
        # Not a session in the background.
        (None, ""),
        ("", ""),
        # Nothing a job could be called, least of all an option of `claude stop`.
        ("/", ""),
        ("/home/dev/.claude/jobs/--all", ""),
    ],
)
async def test_a_bridge_registers_with_the_job_of_its_environment(
    short_dir: Path, monkeypatch: pytest.MonkeyPatch, folder: str | None, job_id: str
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "sess-9")
    monkeypatch.delenv("CLAUDE_JOB_DIR", raising=False)
    if folder is not None:
        monkeypatch.setenv("CLAUDE_JOB_DIR", folder)
    cli = asyncio.StreamReader()
    cli.feed_data(json.dumps(INITIALIZE).encode() + b"\n")

    async def stdin() -> asyncio.StreamReader:
        return cli

    monkeypatch.setattr(bridge_module, "_stdin_lines", stdin)
    monkeypatch.setattr(bridge_module, "_install_exit_signals", lambda: None)
    monkeypatch.setattr(bridge_module, "write", lambda frame: None)
    monkeypatch.setattr(paths, "socket_path", lambda: short_dir / "channel.sock")
    sink = RecordingSink()
    server = AttachServer(short_dir / "channel.sock", sink)
    await server.start()
    bridge = asyncio.create_task(bridge_module.serve())
    try:
        attachment = await heard(sink)
        assert (attachment.session_id, attachment.job_id) == ("sess-9", job_id)
    finally:
        cli.feed_eof()
        await asyncio.wait_for(bridge, timeout=10)
        await server.stop()


def test_a_bridge_with_no_job_says_nothing_of_one() -> None:
    assert "job_id" not in wire.register("sess-9", "/repo", 4242, "2.1.354")


@pytest.mark.parametrize("job_id", [None, 743, ["743c8df2"], "--all", "two words", "x" * 65])
async def test_what_cannot_be_a_job_is_none_to_the_daemon(short_dir: Path, job_id: Any) -> None:
    sink = RecordingSink()
    server = AttachServer(short_dir / "channel.sock", sink)
    await server.start()

    async def ignored(message: dict[str, Any]) -> None:
        return None

    link = DaemonLink(short_dir / "channel.sock", ignored)
    link.register({**wire.register("sess-9", "/repo", 4242, "2.1.354"), "job_id": job_id})
    link.start()
    try:
        attachment = await heard(sink)
        assert (attachment.session_id, attachment.job_id) == ("sess-9", "")
    finally:
        await link.stop()
        await server.stop()
