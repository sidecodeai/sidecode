"""`/status` and `/skills`, the two commands the device answers itself (A82).

A session is offered them whatever its agent, unless the agent has one of the name that works from
here, as a Codex session with a process does. Both say what the device knows already, so nothing is
started, resumed or asked of a model, and a turn that runs or a terminal in control is no hindrance.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from ..agents.codex import commands as codex_commands
from ..models import AgentAccount, AgentInfo, Command, Session

BUILT_IN = "Built-in"
# The groups whose commands are what the person, a project or a plugin added.
ADDED = ("Skills", "Personal", "Plugins")
MAX_ROWS = 200
MAX_DESCRIPTION = 120

COMMANDS = (
    Command("status", "Show the session's model, settings and context use", anytime=True),
    Command("skills", "List the skills this session can use", anytime=True),
)

# The names a command that needs no turn can have. Whether this one is such a command is for the
# session's list to say: another agent may have a skill of the name.
_LOOKS = frozenset(
    command.name for command in (*COMMANDS, *codex_commands.COMMANDS) if command.anytime
)

_AGENTS = {
    "claude": "Claude Code",
    "codex": "Codex",
    "grok": "Grok Build",
    "pi": "pi",
    "antigravity": "Antigravity",
}


def command_name(params: Mapping[str, Any]) -> str:
    """The name in a `session.command`, with or without the slash a person types."""
    return str(params.get("name") or "").strip().lstrip("/")


def may_only_look(name: str) -> bool:
    """Whether a command of this name may be one that needs no turn, before there is a list."""
    return name in _LOOKS


def offered(listed: Sequence[Command]) -> list[Command]:
    """The agent's commands and the device's own, which stand with the built-in ones."""
    names = {command.name for command in listed}
    grouped = any(command.group for command in listed)
    group = BUILT_IN if grouped else None
    own = [replace(command, group=group) for command in COMMANDS if command.name not in names]
    if not grouped:
        return [*listed, *own]
    built_in = [command for command in listed if command.group == BUILT_IN]
    others = [command for command in listed if command.group != BUILT_IN]
    return [*built_in, *own, *others]


def status_text(session: Session, info: AgentInfo, running: str | None = None) -> str:
    """What is known of the session, a line each.

    `running` is the version of the CLI in a terminal, which may be older than the one installed.
    The answer is part of the conversation, so it names the account's plan and nothing else of it.
    """
    models = {choice.id: choice.label for choice in info.models}
    modes = {choice.id: choice.label for choice in info.permission_modes}
    speeds = {choice.id: choice.label for choice in info.speeds}
    known = {
        "Model": models.get(session.model or "", session.model),
        "Effort": session.effort,
        "Speed": speeds.get(session.speed or "", session.speed),
        "Permission mode": modes.get(session.permission_mode or "", session.permission_mode),
        "Directory": session.cwd,
        "Branch": (session.git or {}).get("branch"),
        "Context": _context(session),
        "Agent": _agent(info, running),
        "Plan": _plan(info.accounts),
        "Session": session.session_id,
    }
    return "\n".join(f"{name}: {value}" for name, value in known.items() if value)


def skills_text(listed: Sequence[Command]) -> str:
    """The skills among a session's commands, or all of them where the agent draws no line."""
    grouped = any(command.group for command in listed)
    skills = [command for command in listed if not grouped or command.group in ADDED]
    if not skills:
        return "no skills are available here"
    kind = "skill" if grouped else "skill or command"
    many = "skills" if grouped else "skills and commands"
    rows = [f"  {_row(command)}" for command in skills[:MAX_ROWS]]
    if len(skills) > MAX_ROWS:
        rows.append(f"  … and {len(skills) - MAX_ROWS:,} more")
    return "\n".join([f"{len(skills):,} {kind if len(skills) == 1 else many}", *rows])


def _row(command: Command) -> str:
    source = command.source or ("plugin" if command.group == "Plugins" else None)
    name = f"{command.name} [{source}]" if source else command.name
    about = command.description
    if len(about) > MAX_DESCRIPTION:
        about = about[: MAX_DESCRIPTION - 1].rstrip() + "…"
    return f"{name}: {about}" if about and about != command.name else name


def _context(session: Session) -> str | None:
    usage = session.usage or {}
    used, window = usage.get("context_used"), usage.get("context_window")
    if not isinstance(used, int):
        return None
    if not isinstance(window, int) or window <= 0:
        return f"{used:,} tokens"
    return f"{used:,} of {window:,} tokens ({round(used * 100 / window)}%)"


def _agent(info: AgentInfo, running: str | None) -> str:
    return " ".join(filter(None, [_AGENTS.get(info.agent, info.agent), running or info.version]))


def _plan(accounts: Sequence[AgentAccount] | None) -> str | None:
    """The plan of the account, where the agent has one alone and its vendor names a plan."""
    if not accounts or len(accounts) > 1:
        return None
    [account] = accounts
    if account.tier:
        return account.tier
    return account.plan.capitalize() if isinstance(account.plan, str) else None
