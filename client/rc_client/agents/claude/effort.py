"""Give a Claude Code that is running another effort level.

The stream-json protocol has a request for it, `apply_flag_settings`, which replaces what
`--effort` said as the CLI started. The answer takes milliseconds, also in the middle of a turn,
which goes on at its old level; the change is for this process alone and writes no settings file.
The Python SDK has no method for it, so it goes through the client's private query object, as a
rename does (A55).
"""

from __future__ import annotations

from typing import Any

from ...logging_setup import logger

log = logger("rc_client.claude.effort")

# How long the CLI has for each of the two answers.
ANSWER_TIMEOUT = 5.0


async def change(client: Any, level: str) -> bool:
    """Have the CLI behind `client` work at `level` from its next turn on; whether it does.

    An older CLI may take the settings and not know this one, so it is asked which level it has
    then. False means that a restart has to do it. `TimeoutError` means that the CLI has not
    answered yet, as on a busy computer: it reads its input in order, so what it is sent next
    has the new level all the same.
    """
    send = getattr(getattr(client, "_query", None), "_send_control_request", None)
    if send is None:
        return False
    wanted = {"subtype": "apply_flag_settings", "settings": {"effortLevel": level}}
    try:
        await send(wanted, timeout=ANSWER_TIMEOUT)
        told = await send({"subtype": "get_settings"}, timeout=ANSWER_TIMEOUT)
    except Exception as exc:
        log.warning("claude took no effort level while it runs", error=str(exc)[:200])
        if isinstance(exc.__cause__, TimeoutError):
            raise TimeoutError from exc
        return False
    return _works_at(told, level)


def _works_at(told: Any, level: str) -> bool:
    """Whether the settings a CLI told of itself have `level` in force.

    A model without effort levels has none, and the CLI keeps the setting for the next model.
    """
    if not isinstance(told, dict):
        return False
    applied, effective = told.get("applied"), told.get("effective")
    if not isinstance(applied, dict) or not isinstance(effective, dict):
        return False
    used = applied.get("effort")
    return used == level or (used is None and effective.get("effortLevel") == level)
