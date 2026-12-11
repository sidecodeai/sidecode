"""Opaque connector credentials and PKCE (A71).

A token is 256 random bits, base64url, behind a prefix that says what it is: ``sco_at_`` for an
OAuth access token, ``sco_rt_`` for a refresh token, ``sco_pat_`` for an access token a person made
for an assistant that takes a static key. Neither has a dot, so no session-token parser ever
takes one for its own, and only their SHA-256 is stored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

ACCESS_PREFIX = "sco_at_"
REFRESH_PREFIX = "sco_rt_"
ACCESS_KEY_PREFIX = "sco_pat_"
CODE_PREFIX = "scc_"
CLIENT_PREFIX = "scd_"
#: RFC 7636: 43 to 128 characters of the unreserved set, for a verifier and an S256 challenge.
_PKCE = re.compile(r"[A-Za-z0-9\-._~]{43,128}")


def new_secret(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def pkce_value(value: object) -> bool:
    return isinstance(value, str) and _PKCE.fullmatch(value) is not None


def s256_matches(verifier: str, challenge: str) -> bool:
    computed = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
    return hmac.compare_digest(computed.rstrip(b"=").decode("ascii"), challenge)
