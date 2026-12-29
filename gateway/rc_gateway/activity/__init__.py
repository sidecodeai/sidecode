"""What each session is doing, in one line under its title (A73, PROTOCOL §4.4).

The gateway works the line out from the session events that pass through it, keeps it in memory only
and lays it over the sessions it sends the account's apps. The hub feeds the `ActivityFeed` and
sends every app frame through it; nothing else reads it: no push, no log, no voice assistant, no
task board and no connected app.
"""

from .feed import ActivityFeed
from .model import FIELD

__all__ = ["FIELD", "ActivityFeed"]
