"""How a sentence gives a secret away, in the two languages the apps speak.

It names one, says something about it, and has it: "the password for bob was reset to hunter2". What
it says varies without end, so the words between the two are taken together, in any order, and what
comes after them is judged by itself: most sentences about a password give none away.
"""

from __future__ import annotations

import re
from re import Match

from .rule import MASK, WIDE, compiled, rule

_PASSWORD = r"pass(?:word|wd|phrase|code)|pwd|密码|口令"
_KEY = r"authorization|(?:api|access|private|secret|encryption|signing)[ _-]?key|密钥|令牌|私钥"
#: What names a secret only where a sentence goes on to give one: "token test2" does not.
_OTHER = (
    r"secret|token|credentials?|凭据|[_-](?:key|pass)|pass(?=\s*:)"
    r"|(?:recovery|backup|verification|security|one-time|login)\s+code"
)
_NAMES = rf"(?:{_PASSWORD}|{_KEY}|{_OTHER})"
#: Whose it is: "for bob", "of the root account", "on 10.0.0.5:5432".
_OWNER = (
    r"(?:\s+(?:for|of|on|in)\s+(?:(?:the|your|my|our)\s+)?(?:[\w.@/\"'`-]|:(?=\d))++"
    r"(?:\s+(?:user|account|role|database|server))?+)?+"
)
#: What else a sentence may say first, "you asked for", "(root)", "我先帮你", up to the next name or
#: the end of the clause.
_ON_THE_WAY = rf"(?:(?!{_NAMES})(?:[^.,;!?\uff0c\u3002\uff1b\uff01\uff1f]|\.(?!\s))){{1,60}}?"
#: What leads from the name to the secret: "has been changed to", "已重置为", an arrow.
_LINK = (
    r"(?:\s*+(?:[:=\uff1a→]|->"
    r"|(?<=\s)(?:is|are|was|be|been|has|have|will|now|to|as|from|set|reset|changed|updated)\b"
    r"|是|为|成|到|从|已经?|被|现在|重置|修改|更改|更新|设置|设定|变更|改|设|换)){1,12}+"
)
#: The links that a value follows, and those that nothing but one does: a word of the other
#: language is no part of a Chinese sentence.
_GIVES = re.compile(r"(?:[:=\uff1a→]|->|\bto)$")
_GIVES_IN_CHINESE = re.compile(r"[是为成到]$")
#: A bracket or a curly quote before the value. The straight ones are a part of it.
_OPENS = "(\uff08\u300c\u300e\u3010\u2018\u201c"
#: The value: what is quoted, or all up to the next space, without a bracket that closes after it.
#: In "the private key password is" the second word is no value but the name that counts.
_VALUE = (
    rf"""(?!{_NAMES}(?![\w-]))"""
    rf"""(?:\\?"[^"]*"?|'[^']*'?|`[^`]*`?"""
    rf"""|[^\s"'`{WIDE}](?:[^\s){WIDE}]|\)(?![.,;:]*(?:[\s{WIDE}]|$)))*)"""
)

_IS_PASSWORD = compiled(_PASSWORD, any_case=True)
_MARKS = "\"'`.,;:!?()[]<>*"
#: A lower-case word, or some joined, or one in capitals: sentences have them, passwords seldom do.
_ORDINARY = re.compile(r"[a-z]+(?:[-'][a-z]+)*|[A-Z]+")
#: What a setting is changed to when it is changed to no password.
_NO_VALUES = frozenset(
    {
        "blank",
        "empty",
        "false",
        "it",
        "nil",
        "none",
        "null",
        "off",
        "on",
        "optional",
        "required",
        "something",
        "string",
        "true",
        "unset",
    }
)
#: `60s`, `2.5k`, `128-bit`, `42/42`, `8+`; and what has a digit in its name, or is a version.
_AMOUNT = re.compile(r"\d[\d.,:/x%+~\u2013-]*[A-Za-z]{0,5}")
_UNIT = compiled(
    r"\s*(?:(?:(?:or|to)\s+(?:more|\d+)\s+)?"
    r"(?:char|letter|digit|byte|bit|word|day|hour|minute|second|time)"
    r"|[位个字天次条秒]|小时|分钟)",
    any_case=True,
)
_KNOWN = re.compile(
    r"(?:base\d\d|sha-?\d+|md5|utf-?\d+|oauth\s?\d|ed25519|x25519|rsa-?\d+|aes-?\d+|[hr]s\d{3}"
    r"|es\d{3}|x\.?509|argon2(?:id?|d)?|pbkdf2|v\d[\d.]*|[a-z]+\(\d+\)?)(?:-[a-z]+)*",
    re.IGNORECASE,
)
#: A file: what a secret is read from, and what a search for its name is about.
_PLACE = re.compile(r"(?:~|\.\.?)?/\S*|\S*/|[\w@./-]+\.[a-z]{1,5}")


def _said(found: Match[str]) -> str:
    name, between, value = found.groups()
    word, link = value.strip(_MARKS), between.strip(_OPENS + " ")
    if _gives(name, link, word, found.string[found.end() :]):
        return f"{name}{between}{MASK}"
    return found.group()


def _gives(name: str, link: str, word: str, after: str) -> bool:
    """Whether ``word`` is the secret of that ``name``."""
    if not link:
        # Next to the name, or in a bracket after it, stands anything: "password reset (409)".
        return len(word) >= 6 and _nobody_writes(word)
    if _AMOUNT.fullmatch(word) and _UNIT.match(after):
        return False
    if link.endswith(("from", "从")) or not _IS_PASSWORD.search(name):
        return _nobody_writes(word) and not (_AMOUNT.fullmatch(word) and len(word) < 6)
    if _KNOWN.fullmatch(word) or word.lower() in _NO_VALUES:
        return False
    if _ORDINARY.fullmatch(word):
        # Given away as such words are: "Password: hunter", and nothing after it.
        return bool(_GIVES_IN_CHINESE.search(link) or (not after and _GIVES.search(link)))
    if _IS_PASSWORD.search(word) and not any(map(str.isdigit, word)):
        return False  # The name of one, again: `RC_PASSWORD`, "Your new password".
    return word.isascii() and any(map(str.isalnum, word))


def _nobody_writes(word: str) -> bool:
    """A word with a digit in it, and no name of a file, an algorithm or a version."""
    return (
        any(map(str.isdigit, word))
        and " " not in word
        and not _KNOWN.fullmatch(word)
        and not _PLACE.fullmatch(word)
    )


def _if_nobody_writes(found: Match[str]) -> str:
    before, value = found.groups()
    word = value.strip(_MARKS)
    if not _nobody_writes(word) or _AMOUNT.fullmatch(word):
        return found.group()
    return f"{before}{MASK}"


RULES = (
    rule(
        rf"""(?<![\w.$-])([\w.-]*(?:{_PASSWORD}|{_KEY})["'`]?)"""
        rf"""({_OWNER}{_LINK}\s*+[{_OPENS}]?+|\s*+[{_OPENS}]|\s+|(?<=[\u4e00-\u9fff]))"""
        rf"""({_VALUE})""",
        _said,
        any_case=True,
    ),
    rule(
        rf"""(?<![\w.$-])([\w.-]*(?:{_OTHER})["'`]?)"""
        rf"""({_OWNER}{_LINK}\s*+[{_OPENS}]?+)({_VALUE})""",
        _said,
        any_case=True,
    ),
    # Farther from the name it has to look the part, and so has the second of "from S to T".
    rule(
        rf"((?<![\w.$-])[\w.-]*{_NAMES}{_ON_THE_WAY}{_LINK}了?\s*+[{_OPENS}]?+)"
        rf"(?!(?<=:)\d)(?=[^\s{WIDE}]*\d)({_VALUE})",
        _if_nobody_writes,
        any_case=True,
    ),
    rule(
        rf"(\b(?:use|using|with|enter|type)\s+)(\S+)(?=\s+as\s+(?:the|your|its|a)\s+(?:{_PASSWORD}))",
        _if_nobody_writes,
        any_case=True,
    ),
    rule(
        rf"(\b(?:log\s?in|login|sign\s?in|credentials)\b[^/]{{0,40}}\s/\s+)({_VALUE})",
        _if_nobody_writes,
        any_case=True,
    ),
    # A number is a secret only where it signs someone in.
    rule(
        r"((?:\b(?:(?-i:PIN|OTP)|(?:recovery|backup|verification|security|one-time|login)\s+code)"
        rf"|验证码)(?:{_LINK})?+\s*+)\d{{4,8}}(?![\w.])",
        any_case=True,
    ),
)
