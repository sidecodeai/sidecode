"""Every number the suggested replies run on (A83), in one place.

The protocol states most of them (6.2), and the privacy policy the rounds and characters the model
is given, so a change here is a change to both.
"""

from __future__ import annotations

#: Seconds one suggestion takes at most, under the 20 an app waits for a reply.
WHOLE_SECONDS = 19
#: The model call's share of them: what the reading left, between these two.
MODEL_LEAST_SECONDS = 6
MODEL_TIMEOUT_SECONDS = 10

#: A page of a session's history, in events, and the seconds all the reading may take. A computer
#: that is short of memory can stand still for ten of them and answer after all.
HISTORY_EVENTS = 200
HISTORY_SECONDS = WHOLE_SECONDS - MODEL_LEAST_SECONDS
#: Pages read at most, older ones only until one has a message of the person's, and the seconds each
#: of those may take of what the newest one left.
HISTORY_PAGES = 3
OLDER_SECONDS = 2
#: Rounds the model reads, the newest, and the characters of them all together.
ROUNDS = 4
WINDOW_MAX_CHARS = 8000
#: Characters of what the agent said last, from its beginning and from its end: what it asks stands
#: at the end. An earlier round's last words get less.
LAST_WORDS = (1000, 3000)
EARLIER_WORDS = (300, 500)

#: The longest suggestion, in characters.
TEXT_CHARS = 100

#: The answer is one line; the rest of the ceiling is for a model that thinks before it gives one
#: and would otherwise end with none.
MAX_OUTPUT_TOKENS = 1000
#: Model calls made for one account in a minute. One is counted before the device is asked for the
#: history, whatever comes of it, so no more conversations are read either.
CALLS_PER_MINUTE = 10
MINUTE_MS = 60 * 1000
#: Requests one app's socket has waiting; any over them are answered `rate_limited` at once. An app
#: asks about the one conversation it shows, so it has several only while a person leafs through
#: many.
WAITING_PER_CONNECTION = 8
#: Histories read from one device at a time, each up to `HISTORY_PAGE_BYTES` of the board's limits.
#: A read waits for a device that reconnects, so an account's devices do not share them.
READS_PER_DEVICE = 2
#: Seconds a refusal of the policy answers for its account without asking again.
REFUSAL_SECONDS = 60

#: Sessions whose answer is held in memory; the one longest unasked goes first.
HELD_MAX = 2000
#: Seconds a gateway that stops waits for the policy's answers, which may be making a token.
CLOSING_SECONDS = 2
