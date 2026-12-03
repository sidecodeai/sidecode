"""The account's Antigravity tier, in `agy`'s own words (A68, 4.2).

`agy` names it in its answer to `session/new`, `session/load` and `session/resume`, as
`_meta.antigravity.tier.name`, and nowhere else the device reads: neither the usage query nor the
list carries it. The device keeps the latest name a session's answer gave in its own state, so a
restart or an update keeps it, and a `device.agents` reply carries it as the account's `tier`. The
device opens no conversation only to learn it, because `agy` keeps even one that never took a
prompt, and forgets it when `agy`'s list finds nobody signed in.
"""

from __future__ import annotations

from typing import Any


def tier_name(result: dict[str, Any]) -> str | None:
    """The tier an answer names, as `agy` wrote it; None when it names none."""
    meta = result.get("_meta")
    vendor = meta.get("antigravity") if isinstance(meta, dict) else None
    tier = vendor.get("tier") if isinstance(vendor, dict) else None
    name = tier.get("name") if isinstance(tier, dict) else None
    return name if isinstance(name, str) and name.strip() else None
