"""What an adapter found when it looked for the terminal that has a session open (A81)."""

from __future__ import annotations

from dataclasses import dataclass

from ..procscan import Proc


@dataclass(frozen=True, slots=True)
class Holding:
    """`held` is None when the look could not be finished, which is never taken for nobody.

    `path` is the file the agent keeps the session in, and `proc` the terminal's process, where
    there is exactly one it can be.
    """

    held: bool | None
    path: str | None = None
    proc: Proc | None = None


# The one thread the files that name a terminal are read in (`own_thread`).
THREAD = "terminal-look"
NOBODY = Holding(False)
UNKNOWN = Holding(None)
