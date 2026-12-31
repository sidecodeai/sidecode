"""What this device offers for Claude Code, and how one of its sessions is built."""

from __future__ import annotations

import asyncio

from ...channel import shim
from ...channel.versions import runs_tool_batch_hooks
from ...models import AgentInfo, Choice, Command
from ...rounds import own_thread
from ..base import SessionRunner
from ..past import OpenedSession, PastPage, PastQuery
from ..registry import CloseSpec, CommandsSpec, DetectContext, PastSpec, RenameSpec, RunnerSpec
from . import account, command_lists, ending, model_names, past, personal, renaming, runtime
from .adapter import ClaudeRunner
from .commands import offered

AGENT = "claude"

# Aliases: the CLI picks the version behind each, and `model_names.py` asks it which.
MODELS = [
    Choice("default", "Default"),
    Choice("fable", "Fable"),
    Choice("opus", "Opus"),
    Choice("sonnet", "Sonnet"),
    Choice("haiku", "Haiku"),
]
PERMISSION_MODES = [
    Choice("default", "Ask before edits"),
    Choice("acceptEdits", "Auto-accept edits"),
    Choice("plan", "Plan mode"),
    Choice("bypassPermissions", "Bypass permissions"),
]
EFFORTS = [
    Choice("low", "Low"),
    Choice("medium", "Medium"),
    Choice("high", "High"),
    Choice("xhigh", "Extra high"),
    Choice("max", "Max"),
]
CAPABILITIES = [
    "takeover",
    "interrupt",
    "queue",
    "attachments",
    "effort",
    "history",
    "worktree",
    # A command is the text of a turn on a session the device runs, and typed into the
    # terminal of a shared one (A40, A80).
    "commands",
    # A85: one that is sent during a turn waits in the queue.
    "queue_commands",
    # A81: the transcripts, however old.
    "past_sessions",
    # A55: the SDK's `rename_session` request, `/rename` typed into a terminal, or
    # the transcript's own rows.
    "rename",
    # A61: `/exit` typed into the terminal, or SIGTERM to the CLI holding the session.
    "close_terminal",
]

# What an app may change on a `shared` session, because the device can type it
# into the terminal (A40). The permission mode has no command to type, so it
# stays what the terminal set and an app draws it as a value (A17).
SHARED_SETTINGS_KEYS = ["model", "effort"]

# `default` means "do not pass a model"; the real id arrives from the SDK init
# message and is reported later as `meta.model`.
DEFAULT_MODEL = "default"
# The thread the transcripts are read on for a page of older sessions (`own_thread`).
PAST_THREAD = "past-claude"


async def detect(context: DetectContext) -> AgentInfo:
    path = runtime.resolve_binary()
    version = await runtime.probe_version(path) if path else None
    # An agent that is not here is not signed in anywhere either, and the wire
    # says "the device did not look" by leaving `accounts` out altogether (A33).
    accounts = None
    models = list(MODELS)
    if path:
        accounts, models = await asyncio.gather(
            account.detect(context.limits, proxy=context.proxy),
            model_names.named(path, MODELS, context.claude_sources),
        )
    # Typing into the terminal is the shim's doing, so what it can do depends
    # on the shim being installed and first on PATH. Stopping a turn is the
    # same keystroke route — Escape — so it rides on the same condition (A42).
    # Attachments need only the channel the shim loads: the words it carries
    # end with the paths of the files the device wrote (A49). Steering rides on
    # the turn hooks in the settings file the shim passes, and on a Claude Code
    # recent enough to run the one for a batch of tool calls (A51). In a session
    # the device runs, one of that version is handed the message itself (A84).
    attachable = shim.status().ready
    steers = runs_tool_batch_hooks(version)
    return AgentInfo(
        agent=AGENT,
        available=bool(path),
        version=version,
        path=path,
        models=models,
        default_model=DEFAULT_MODEL,
        permission_modes=list(PERMISSION_MODES),
        default_permission_mode="default",
        efforts=list(EFFORTS),
        default_effort=None,
        capabilities=[*CAPABILITIES, "steer"] if steers else list(CAPABILITIES),
        attach="channel",
        attach_ready=attachable,
        shared_interrupt=attachable,
        shared_settings=attachable,
        shared_settings_keys=list(SHARED_SETTINGS_KEYS) if attachable else None,
        shared_attachments=attachable,
        shared_steer=attachable and steers,
        accounts=accounts,
    )


async def commands(spec: CommandsSpec) -> list[Command]:
    """What a Claude session offers with no process of the device's to ask (A80).

    A `claude` in a terminal reads the person's own settings, so it has their plugins, which the
    sessions the device starts do without; their skills and commands both have.
    """
    in_terminal = spec.session.control in ("shared", "terminal")
    sources = command_lists.TERMINAL_SOURCES if in_terminal else spec.claude_sources
    cwd = spec.session.cwd
    if not spec.path:
        return offered([], in_terminal)
    plugin = await personal.plugin_for(sources)
    return offered(await command_lists.reported(spec.path, cwd, sources, plugin), in_terminal)


async def rename(spec: RenameSpec) -> str:
    """Rename a Claude session by the route its state allows (A55, `renaming.py`)."""
    return await renaming.rename(spec)


async def close_terminal(spec: CloseSpec) -> bool:
    """A61: quit the CLI a terminal runs the session in (`ending.py`)."""
    return await ending.close_terminal(spec)


async def past_sessions(spec: PastSpec, query: PastQuery) -> PastPage:
    """A81: the sessions Claude Code has a transcript of (`past.py`)."""
    return await own_thread(PAST_THREAD, past.page, query)


async def open_past(spec: PastSpec, session_id: str) -> OpenedSession | None:
    return await own_thread(PAST_THREAD, past.open_session, session_id)


async def build_runner(spec: RunnerSpec) -> SessionRunner:
    session = spec.session
    return ClaudeRunner(
        spec.channel,
        binary=spec.info.path,
        cwd=session.cwd,
        model=session.model,
        permission_mode=session.permission_mode,
        effort=session.effort,
        resume=spec.resume,
        session_id=session.session_id,
        setting_sources=list(spec.claude_sources),
        steers=runs_tool_batch_hooks(spec.info.version),
        on_turn_end=spec.on_turn_end,
        on_session_id=spec.on_session_id,
    )
