"""The command rows of a Claude Code that does not say which commands are its own (A80).

2.1.358 marks each of its own with `builtin` and names the source of the others. 2.1.259 reports a
name, a description, a hint and aliases, and the source stands in the description alone. A row that
tells nothing is taken for Claude Code's own, so it is offered only when it is one of those looked
at: a command of the person's must not bring `/config` or a cloud review along with it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

# How the description ends, and what the newer builds call the same source.
_ENDINGS = {
    " (project)": "project",
    " (user)": "user",
    " (claude.ai sync)": "synced",
    " (managed)": "managed",
}
_WORKFLOW = " (dynamic workflow)"


def marked(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The rows with what a newer Claude Code would say of each; as they are where one says it."""
    if any("builtin" in row for row in rows):
        return list(rows)
    return [row if row.get("source") else {**row, **_marks(row)} for row in rows]


def _marks(row: Mapping[str, Any]) -> dict[str, Any]:
    description = str(row.get("description") or "")
    for ending, source in _ENDINGS.items():
        if description.endswith(ending):
            return {"source": source, "descriptionEnding": ending}
    if ":" in str(row.get("name") or ""):
        # A plugin's, which no source is named for: none of Claude Code's own has a colon.
        return {}
    if description.endswith(_WORKFLOW):
        return {"builtin": True, "source": "workflow", "descriptionEnding": _WORKFLOW}
    return {"builtin": True}
