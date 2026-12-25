"""Every number the project summaries run on (A74), in one place."""

from __future__ import annotations

#: Seconds between the starts of two refreshes of a session. One that stopped before the end of
#: the history goes on without waiting.
SESSION_INTERVAL_SECONDS = 60
#: Seconds between the starts of two overviews of a project. An interim one does not count.
PROJECT_INTERVAL_SECONDS = 60
#: What is left of an interval is waited for, not refused, when it is no more than this: a caller
#: who asks once a minute comes a moment early as often as a moment late, and always gets a new one.
INTERVAL_WAIT_SECONDS = 5

#: Sessions this gateway process reads at once: each holds a part of its conversation in memory
#: while it waits for the model. One account's sessions take half of those places at most.
CONCURRENT_REFRESHES = 8
REFRESHES_PER_ACCOUNT = 4
#: Model calls this gateway process makes at once, one of them kept for overviews, so that an
#: overview somebody waits for never queues behind long conversations.
CONCURRENT_CALLS = 4
CALLS_KEPT_FOR_OVERVIEWS = 1
#: Model calls one account may cause in a rolling hour, ten a minute: abuse protection, not an
#: allowance.
HOURLY_CALLS_PER_ACCOUNT = 600
#: Seconds a refusal answers for its account, the policy's or the model's over the account's
#: allowance. It is no failure, and what is begun after that goes on from where it stopped.
REFUSAL_SECONDS = 60
#: Seconds a session, or a project's overview, waits after the first, second and every later
#: failure in a row.
BACKOFF_SECONDS = (60, 300, 1800)

#: Characters one model call is given: of rendered conversation, or of the sessions' summaries.
CHUNK_CHARS = 80_000
#: One history page: events asked for, seconds and bytes of the reply.
HISTORY_PAGE_EVENTS = 200
HISTORY_PAGE_SECONDS = 10
HISTORY_PAGE_BYTES = 4 * 1024 * 1024
#: Events asked for when a whole page could not be had: at 64 KiB an event at most, they fit the
#: bytes above.
HISTORY_SMALL_PAGE_EVENTS = 50
#: Pages read for one model call, however little they come to, so that a long conversation is
#: never held in memory whole.
PAGES_PER_CHUNK = 10

#: Seconds one model call may take, which is all that bounds its answer.
MODEL_TIMEOUT_SECONDS = 90

#: One refresh of a session, from when it was asked for to its last model call's end, and when that
#: call may begin at the latest. The next refresh goes on from where it stopped.
REFRESH_SECONDS = 900
LAST_CHUNK_SECONDS = REFRESH_SECONDS - MODEL_TIMEOUT_SECONDS
#: How long a project's work waits for the refreshes it began with, and how long the overview it
#: then writes may wait for its turn at the model.
READING_SECONDS = 120
OVERVIEW_TURN_SECONDS = 120
#: What an overview needs before a call has to answer.
OVERVIEW_SECONDS = 20
#: Sessions of a project that are summarized, the newest.
SESSIONS_PER_PROJECT = 30
#: Seconds a summary is kept after nothing holds its session any more.
LET_GO_SECONDS = 900
#: Seconds a gateway that stops waits for the policy's answers, which may be making a token. The
#: stop's other waits, of up to five seconds each, leave no more of what Docker gives it.
CLOSING_SECONDS = 3

#: Characters of a session's summary and of an overview, of one entry of either, and the entries
#: of each list.
SUMMARY_TEXT_CHARS = 800
SUMMARY_PROGRESS = 8
SUMMARY_CONCLUSIONS = 10
SUMMARY_ATTENTION = 8
OVERVIEW_TEXT_CHARS = 1200
OVERVIEW_ENTRIES = 10
ENTRY_CHARS = 240
#: Characters of a session's title in an overview's prompt.
TITLE_CHARS = 200

#: Projects of one account whose overview is kept in memory; the least recently used goes first.
#: More than anybody asks about in turn, so that asking costs nothing where nothing is new.
OVERVIEWS_PER_ACCOUNT = 100
