"""Where Claude Code keeps what is the person's: settings, plans, skills, commands."""

from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    """`~/.claude`, or what `CLAUDE_CONFIG_DIR` names, as Claude Code itself has it."""
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(configured) if configured else Path.home() / ".claude"
