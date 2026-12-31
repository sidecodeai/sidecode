"""What this device offers for pi, and how one of its sessions is built."""

from __future__ import annotations

from ...errors import RcError
from ...models import AgentInfo, Command
from ...rounds import own_thread
from ..base import SessionRunner
from ..past import OpenedSession, PastPage, PastQuery
from ..registry import CloseSpec, CommandsSpec, DetectContext, PastSpec, RenameSpec, RunnerSpec
from . import account, ending, install, naming, past, runtime, slash
from . import catalog as catalogue
from .adapter import PiRunner

AGENT = "pi"
# The thread the session files are read on for a page of older sessions (`own_thread`).
PAST_THREAD = "past-pi"

# `attachments`: pi's `prompt` and its extension both take base64 image content
# (A26), and any other file is named in the words by its path (A78).
# No `takeover`: a pi the device is attached to is already shared, and one it is
# not attached to has no IPC surface to take anything over from.
CAPABILITIES = [
    "worktree",
    "interrupt",
    "queue",
    "steer",
    "attachments",
    "effort",
    "history",
    "commands",
    "queue_commands",
    # A81: the session files, however old.
    "past_sessions",
    # A55: the RPC child's `set_session_name`, the extension's `set_name`, or the
    # session file for one nothing holds.
    "rename",
    # A61: the extension's `shutdown`, or SIGTERM to the pi it runs in.
    "close_terminal",
]


async def detect(context: DetectContext) -> AgentInfo:
    path = runtime.resolve_binary()
    version = await runtime.probe_version(path) if path else None
    catalog = await catalogue.load(path)
    accounts = await account.detect(context.limits, context.proxy) if path else None
    return AgentInfo(
        agent=AGENT,
        available=bool(path),
        version=version,
        path=path,
        models=list(catalog.models),
        default_model=catalog.default_model,
        # pi has no permission system of its own; these three are the device's,
        # enforced by the extension it installs (A26).
        permission_modes=list(catalogue.PERMISSION_MODES),
        default_permission_mode=catalogue.DEFAULT_PERMISSION_MODE,
        efforts=list(catalog.efforts),
        default_effort=catalog.default_effort,
        capabilities=list(CAPABILITIES),
        # The extension runs inside the pi process, so an attached session can
        # be interrupted, re-modelled and handed images like any other.
        attach="extension",
        attach_ready=install.ready(),
        shared_interrupt=True,
        shared_settings=True,
        shared_attachments=True,
        accounts=accounts,
    )


async def commands(spec: CommandsSpec) -> list[Command]:
    """What a pi session offers with no process running (A27).

    The working directory is not consulted: the session would be resumed with
    `--no-approve`, which makes pi ignore that directory's own prompts and
    skills, so only the global ones can be promised.
    """
    return slash.offline()


async def past_sessions(spec: PastSpec, query: PastQuery) -> PastPage:
    """A81: the sessions pi has a file of (`past.py`)."""
    return await own_thread(PAST_THREAD, past.page, query)


async def open_past(spec: PastSpec, session_id: str) -> OpenedSession | None:
    return await own_thread(PAST_THREAD, past.open_session, session_id)


async def build_runner(spec: RunnerSpec) -> SessionRunner:
    if not spec.info.path:
        raise RcError("agent_unavailable", "pi is not installed on this device")
    session = spec.session
    return PiRunner(
        spec.channel,
        binary=spec.info.path,
        cwd=session.cwd,
        # `--session-id` creates the session when it is new and reopens it when
        # it is not, so resuming and starting take the same path.
        session_id=spec.resume or session.session_id,
        model=session.model,
        effort=session.effort,
        permission_mode=session.permission_mode or catalogue.DEFAULT_PERMISSION_MODE,
        on_turn_end=spec.on_turn_end,
        on_session_id=spec.on_session_id,
    )


async def rename(spec: RenameSpec) -> str:
    """A55: `set_session_name`, the extension's `set_name`, or the session file."""
    return await naming.rename_session(spec)


async def close_terminal(spec: CloseSpec) -> bool:
    """A61: shut down the pi a terminal runs the session in (`ending.py`)."""
    return await ending.close_terminal(spec)
