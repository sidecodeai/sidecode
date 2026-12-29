"""Where a command holds a secret: in its options, in its arguments, or in what it is fed."""

from __future__ import annotations

import re
from re import Match

from .rule import MASK, NAMES, VALUE, WORD, WORDS, Replacement, compiled, rule, unless_a_word

#: The headers a command may set in plain sight. Any other may be the one that signs it in.
_PLAIN_HEADERS = frozenset(
    {
        "accept",
        "accept-encoding",
        "accept-language",
        "cache-control",
        "content-type",
        "host",
        "if-none-match",
        "origin",
        "range",
        "referer",
        "user-agent",
    }
)
_QUOTES = "\\\"'"


def _header(found: Match[str]) -> str:
    """`-H 'Name: value'`: the name stays, and so does the value of a header known to be plain."""
    option, header = found.groups()
    name, _, value = header.strip(_QUOTES).partition(":")
    if not value.strip() or name.strip().lower() in _PLAIN_HEADERS:
        return found.group()
    quote = header[: len(header) - len(header.lstrip(_QUOTES))]
    return f"{option}{quote}{name}: {MASK}{quote}"


def _signs_in(found: Match[str]) -> str:
    """`-u name:password`."""
    option, word = found.groups()
    return f"{option}{MASK}" if ":" in word else found.group()


def _may_sign_in(found: Match[str]) -> str:
    """The same of any command: not `git push -u`, `date -u +%H:%M`, `docker run -u 1000:1000`."""
    name, _, other = found.group(2).partition(":")
    if name.startswith("+") or name == other or (name + other).isdigit():
        return found.group()
    return _signs_in(found)


#: A header, in quotes or as a list of words has it, without.
_HEADER = rf"(?:[\w-]+:\s+(?:(?i:bearer|basic|digest|token)\s+)?)?+{WORD}"

#: Commands, and an option of theirs that takes a secret without saying so.
_OPTIONS = (
    (
        r"sshpass|login|mongo\w*|twine|cqlsh|psexec|rdesktop|nxc|crackmapexec|user(?:add|mod)",
        r"-p\s*",
    ),
    (r"(?:mysql|mariadb)\w*", r"-p"),
    (r"7z\w?|(?:un)?rar", r"-h?p"),
    (r"(?:un)?zip", r"-\w*?P\s*"),
    (r"sqlcmd|bcp|ipmitool", r"-P\s*"),
    (r"ssh-keygen", r"-[NP]\s*"),
    (r"ldap\w+", r"-w\s*"),
    (r"redis-cli", r"-a\s+"),
    (r"snmp\w+", r"-[AXc]\s+"),
    (r"smbclient", r"-U\s*[^\s%]+%"),
    (r"lftp", r"-u\s*[^\s,]+,"),
    (r"sqlplus", r"[\w.]+/"),
    (r"openssl", r"-[kK]\s+"),
    (r"security\s+(?!find-identity\b)\S+", r"-[pPw]\s+"),
    (r"secrets?\s+set", r"(?:-b\s*|--body[=\s]\s*)"),
    (r"put-parameter", r"--value[=\s]\s*"),
)
#: Commands whose arguments are secrets, or hold one among them.
_ARGUMENTS = (
    r"htpasswd|openssl\s+passwd|mkpasswd|wpa_passphrase|ansible-vault\s+encrypt_string"
    r"|networksetup\s+-setairportnetwork|rabbitmqctl\s+(?:add_user|change_password)"
    r"|vault\s+(?:write|kv\s+put)|mc\s+alias\s+set|rclone\s+obscure|bw\s+(?:login|unlock)"
    r"|poetry\s+config\s+http-basic\.\S+"
)
#: The name of a secret and the value after it, of a command that sets one.
_NAMED = rf"\s++[\w./:@-]*(?:{NAMES}|key|auth)[\w.]*\s+(?!-)"

#: Commands, what of the rest of one is a secret, and what goes in its place.
_OWN: tuple[tuple[str, re.Pattern[str], Replacement], ...] = (
    (r"curl", compiled(rf"(\s-\w*?H\s*)({_HEADER})"), _header),
    (r"curl", compiled(rf"(\s-\w*?[uU]\s*)({WORD})"), _signs_in),
    (r"https?|xh", compiled(rf"(\s-a\s+)({WORD})"), _signs_in),
    *((command, compiled(rf"(\s{option}){VALUE}"), rf"\1{MASK}") for command, option in _OPTIONS),
    (_ARGUMENTS, compiled(r"(\s).*\S"), rf"\1{MASK}"),
    (
        r"config(?:ure)?\s+set|setx|setenv|set(?=\s+-)",
        compiled(rf"\A((?:\s+-\w+)*{_NAMED}){VALUE}", any_case=True),
        rf"\1{MASK}",
    ),
    # A sentence says these as well: "Set keyboard shortcuts", "the config has a token now".
    (r"set", compiled(rf"\A({_NAMED})({VALUE})", any_case=True), unless_a_word),
    (r"config", compiled(rf"({_NAMED})({VALUE})", any_case=True), unless_a_word),
    (
        r"(?:vault|wandb)\s+login|snyk\s+auth|ngrok\s+authtoken",
        compiled(rf"\A(\s+)({VALUE})"),
        unless_a_word,
    ),
)
_CALLED = [compiled(rf"\b(?:{command})\b", any_case=True) for command, _, _ in _OWN]
_ANY_CALLED = compiled(rf"\b(?:{'|'.join(command for command, _, _ in _OWN)})\b", any_case=True)
#: One command of a line, up to the operator that ends it. What is quoted is read whole.
_COMMAND = re.compile(r"""(?:[^"'\\|;&]++|"(?:[^"\\]|\\.)*+"?|'[^']*+'?|\\.)++""")


def _in_each_command(line: str) -> str:
    return _COMMAND.sub(_in_a_command, line) if _ANY_CALLED.search(line) else line


def _in_a_command(found: Match[str]) -> str:
    line = found.group()
    for command, (_, secret, replacement) in zip(_CALLED, _OWN, strict=True):
        called = command.search(line)
        if called is not None:
            line = line[: called.end()] + secret.sub(replacement, line[called.end() :])
    return line


#: What reads a secret from its standard input, and what prints one.
_READS_ONE = re.compile(
    r"\bsudo\s+(?:-\w+\s+)*-\w*S|--[\w-]*(?:stdin|pass|token|secret)|passwd\b|\blogin\b"
    r"|\bsecrets?\s|\benv\s+add\b|\bbase64\b",
    re.ASCII,
)
_PRINTS = re.compile(r"(\b(?:echo|printf)\s).+", re.ASCII)


def _fed(line: str) -> str:
    """`echo secret | command`, of a command that reads a secret."""
    parts = line.split("|")
    for index, reader in enumerate(parts[1:]):
        if _READS_ONE.search(reader):
            parts[index] = _PRINTS.sub(rf"\1{MASK} ", parts[index])
    return "|".join(parts)


RULES = (
    rule(r"-----BEGIN .*", MASK),
    _in_each_command,
    rule(rf"(?<![\w-])((?:-H|--header)(?:=|\s*))({_HEADER})", _header),
    rule(rf"(?<![\w-])((?:-u|--(?:proxy-)?user)(?:=|\s*))({WORD})", _may_sign_in),
    # `--token value`, `--db-password=value`, `-storepass value`, `--key=value`.
    rule(
        rf"(?<![\w-])(?=--?(?:[\w-]*{NAMES}|(?:[a-z0-9]+[_-])*{WORDS}(?![a-z0-9])))"
        rf"(--?(?![\w-]*stdin\b)[\w-]++(?:=|\s++(?!-))){VALUE}",
        any_case=True,
    ),
    rule(rf"(<<<\s*){WORD}"),
    _fed,
    rule(r"(\bpass:)\S+"),
    rule(r"(\b(?:password|identified\s+(?:with\s+\S+\s+)?by)\s+)'[^']*'?", any_case=True),
    rule(rf"(\bpassword\s+for\s+\S+\s*=\s*){VALUE}", any_case=True),
)
