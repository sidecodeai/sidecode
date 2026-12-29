"""Where a field holds a secret: a setting, a header, a body in JSON, an address."""

from __future__ import annotations

import re
from re import Match

from .rule import MASK, NAMES, VALUE, WORD, WORDS, rule

#: What prose has after "bearer" and "basic": `authentication`, `TypeScript`, `README.md`, `OAuth2`.
_WRITTEN = re.compile(
    r"(?:[A-Z]+|[A-Z]?[a-z]+)(?:[A-Z][a-z]+|[-'./](?:[A-Z]+|[A-Z]?[a-z]+))*\d?\.?", re.ASCII
)


def _scheme(found: Match[str]) -> str:
    """`Bearer <token>`, and not the "bearer tokens" or "Basic authentication" of a sentence."""
    scheme, value = found.groups()
    return found.group() if _WRITTEN.fullmatch(value) else f"{scheme} {MASK}"


RULES = (
    # `NAME=value`, as an environment is set: nobody can tell which of the names are secrets.
    rule(rf"(?<![A-Za-z0-9_])([A-Z][A-Z0-9_]*=)(?!=){VALUE}"),
    rule(rf"(\$env:\w+\s*=\s*){VALUE}", any_case=True),
    rule(rf"(--from-literal(?:=|\s+)[\w.-]+=){VALUE}"),
    # `Authorization: Bearer value`, `Bearer value`, `Cookie: a=b; c=d`.
    rule(
        r"""(\bauthorization\\?["']?\s*[:=]\s*\\?["']?(?:bearer|basic|token|digest|negotiate)\s+)"""
        r"""[^\s"'\\]{5,}""",
        any_case=True,
    ),
    rule(r"\b(Bearer|bearer|BEARER|Basic|basic|BASIC)\s+([\w.~+/=-]{6,})", _scheme),
    rule(r"""(\bcookie\\?["']?\s*:\s*\\?["']?)(?=[\w.-]+=)[^"'\\]+""", any_case=True),
    # `"password": "value"`, `password=value`, `session=value`.
    rule(
        rf"""(["'](?=[\w.-]*{NAMES}|{WORDS}\\?["'])[\w.-]++\\?["']\s*(?::|=>)\s*){WORD}""",
        any_case=True,
    ),
    rule(rf"(?<![\w.-])(?=[\w.-]*{NAMES})([\w.-]++\s*+=(?![=>])\s*+){VALUE}", any_case=True),
    rule(rf"(?<![\w.-])((?:{WORDS}|[\w.-]*[_.-](?:pw|otp|pin))=(?![=>])){VALUE}", any_case=True),
)

#: `name:password@host`, and the query of an address that names no scheme.
ADDRESSES = (
    rule(r"""(?<![\w/@:.+-])(?!mailto:)([\w.+-]+:)[^\s:@/"']+(?=@(?!sha256:)[\w-])"""),
    rule(r"""([?&][\w.~%\[\]-]+=)[^\s&"'#]+"""),
)
