"""Reading a sentence off a terminal that redraws only the cells that changed.

Claude Code writes a line over the one before it and skips every cell that
already holds the right character, and the proxy's screen text marks each skip
with a space. "Set model to Opus for this session only" may therefore read "Set
m del to Opus for this  ession only". Now and then it draws the whole screen
again, and the conversation with it, whose words can be anybody's. So a line
counts only where it begins with the sentence, with letters missing and none
added.
"""

from __future__ import annotations

from collections.abc import Iterable

# How much of a sentence has to be there, and how many letters in a row may be gone: a whole word,
# where the line under it had the same one there. Written over English at random, one sentence in a
# thousand is not read with these, and nothing else is taken for one.
ENOUGH = 0.7
GAP = 7
# The end of a line that was too long for the window.
CUT = "\u2026"
# How much of one word of a few, or of one half of a sentence, has to be there.
HALF = 0.5


def _letters(text: str) -> str:
    return "".join(text.split()).lower()


def _read(line: str, sentence: str) -> tuple[int, bool]:
    """How many letters of the line the sentence takes, and whether enough of it was there."""
    at = found = 0
    for letter in line:
        ahead = sentence.find(letter, at, at + GAP + 1)
        if ahead < 0:
            break
        at = ahead + 1
        found += 1
    return found, found >= ENOUGH * len(sentence)


def begins(line: str, sentence: str) -> bool:
    """Whether the line begins with the sentence, letters missing or not."""
    return _read(_letters(line), _letters(sentence))[1]


def is_only(line: str, sentence: str) -> bool:
    """Whether the line is the sentence and no more, letters missing or not."""
    return begins(line, sentence) and len(_letters(line)) <= len(_letters(sentence))


def is_part(line: str, sentence: str) -> bool:
    """Whether the whole line reads as the sentence, letters missing or the end cut off."""
    letters = _letters(line)
    return letters != "" and _read(letters, _letters(sentence))[0] == len(letters)


def likeliest(line: str, words: Iterable[str]) -> str | None:
    """The one word the line begins with, letters missing or not, of which half is there."""
    read = sorted((_read(_letters(line), _letters(word))[0] / len(word), word) for word in words)
    (second, _), (best, word) = read[-2:]
    return word if best >= HALF and best > second else None


def between(text: str, head: str, tail: str) -> list[str]:
    """What stands between the two halves of a sentence, for every line that begins with it.

    Letters may be missing from both, and are counted over the whole sentence, as the first half
    is short. One too long for the window ends in the middle of the second half, or before it, and
    then what stands there may be cut short itself and keeps the mark of it."""
    first, second = _letters(head), _letters(tail)
    found = []
    for line in map(_letters, text.splitlines()):
        used, _ = _read(line, first)
        if used < HALF * len(first):
            continue
        ends = (at for at in range(used + 1, len(line)) if _ends(line[at:], second, used, first))
        end = next(ends, None)
        if end is None and line.endswith(CUT) and used >= ENOUGH * len(first):
            end = _cut_in(line, used + 1, second)
        if end is not None:
            found.append(line[used:end])
    return found


def _ends(rest: str, tail: str, used: int, head: str) -> bool:
    """Whether the rest of the line begins with the second half, and enough of both is there."""
    read, _ = _read(rest, tail)
    return read >= HALF * len(tail) and used + read >= ENOUGH * (len(head) + len(tail))


def _cut_in(line: str, start: int, tail: str) -> int:
    """Where the tail begins in a line the window's edge cut short, or the end of the line."""
    rest = range(start, len(line) - len(CUT))
    return next((end for end in rest if tail.startswith(line[end : -len(CUT)])), len(line))
