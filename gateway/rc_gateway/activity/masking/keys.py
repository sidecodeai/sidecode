"""What a key looks like, wherever it stands."""

from __future__ import annotations

import re
from itertools import pairwise
from re import Match

from .rule import MASK, rule


def _random_run(found: Match[str]) -> str:
    """A long run of letters and digits that nobody would write: a key, a hash, a session's id.

    In a name, made of words, a character is mostly of the same class as the one before it. In a
    random string it mostly is not, and the parts between its hyphens are seldom short.
    """
    run = found.group()
    parts = [part for part in re.split(r"[-_+/=]+", run) if part]
    if max(map(len, parts), default=0) < 12:
        return run
    pairs = [pair for part in parts for pair in pairwise(map(_class_of, part))]
    changes = sum(before != after for before, after in pairs)
    digits = sum((before == "0") != (after == "0") for before, after in pairs)
    random = digits >= 0.25 * len(pairs) or (digits and changes >= 0.5 * len(pairs))
    return MASK if random else run


def _class_of(char: str) -> str:
    if char.isdigit():
        return "0"
    return "A" if char.isupper() else "a"


RULES = (
    rule(r"\b(?:sk|pk|rk|tskey)[-_][\w-]{8,}", MASK),
    rule(r"\b(?:gh[oprsu]|npm|hf|shp[a-z]{2})_[A-Za-z0-9]{16,}", MASK),
    rule(r"\b(?:github_pat|whsec|lin_api|dop_v1|sco_(?:at|rt|pat)|scc)_[\w-]{8,}", MASK),
    rule(r"\b(?:glpat-|pypi-Ag|xox[a-z]-|xapp-|hv[sbr]\.|SG\.|ya29\.)[\w.-]{8,}", MASK),
    rule(r"\b(?:AKIA|ASIA)[A-Z0-9]{12,}", MASK),
    rule(r"\bAIza[\w-]{20,}", MASK),
    rule(r"\beyJ[\w-]{8,}(?:\.[\w-]*)*", MASK),
    rule(r"\bRC-[0-9A-Z]{4}-[0-9A-Z]{4}\b", MASK),
    rule(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b", MASK),
    # Base64 first, as a whole: a path has its `/` too, so it has to be longer and to stand alone.
    rule(r"(?<![\w/+=.~-])[A-Za-z0-9+/]{32,}={0,2}(?![\w/+=.-])", _random_run),
    rule(r"(?<![\w-])[A-Za-z0-9_-]{20,}", _random_run),
)
