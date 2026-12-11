"""Access tokens for assistants that take a static key instead of a sign-in page (Addendum 2).

A person names one in Settings, Connected apps, and sees it once. It is a grant of kind
``token``: consent version 1, valid for 90 days with no renewal, revoked by Disconnect and by
everything that revokes the account's other sign-ins, and accepted only at ``/mcp``. An account
holds at most 10 live ones.
"""

from __future__ import annotations

import time
import uuid

from .grant_rows import KIND_TOKEN, GrantRecord
from .grant_store import GrantStore
from .limits import ACCESS_KEY_NAME_CHARS, ACCESS_KEY_SECONDS, CONSENT_VERSION, MAX_ACCESS_KEYS
from .names import display_name
from .tokens import ACCESS_KEY_PREFIX, digest, new_secret

TOO_MANY = f"You can have at most {MAX_ACCESS_KEYS} access tokens."


def key_name(value: object) -> str | None:
    """1 to 60 characters on one line, control and format characters stripped; None otherwise."""
    if not isinstance(value, str) or len(value) > ACCESS_KEY_NAME_CHARS:
        return None
    name = display_name(value, fallback="")
    return name or None


async def create(grants: GrantStore, username: str, name: str) -> tuple[GrantRecord, str] | None:
    """The new grant and its token, shown this once; None when the account has 10 live ones."""
    now = int(time.time())
    grant_id = str(uuid.uuid4())
    grant = GrantRecord(
        id=grant_id,
        username=username,
        client_id=f"token:{grant_id}",
        client_name=name,
        client_host="",
        verified=False,
        consent_version=CONSENT_VERSION,
        created_at=now,
        last_used_at=None,
        kind=KIND_TOKEN,
        expires_at=now + ACCESS_KEY_SECONDS,
    )
    key = new_secret(ACCESS_KEY_PREFIX)
    if not await grants.add_key(grant, digest(key), limit=MAX_ACCESS_KEYS, now=now):
        return None
    return grant, key
