"""The connector's fixed numbers (A71): lifetimes, rate limits and size bounds."""

from __future__ import annotations

DAY_SECONDS = 24 * 3600

#: OAuth lifetimes.
ACCESS_TOKEN_SECONDS = 3600
REFRESH_TOKEN_SECONDS = 30 * DAY_SECONDS
CODE_SECONDS = 60
TICKET_SECONDS = 600
#: A grant nobody used for this long is deleted.
GRANT_IDLE_SECONDS = 90 * DAY_SECONDS
#: An account keeps its 20 most recently used OAuth grants; a 21st removes the least recent one.
MAX_OAUTH_GRANTS = 20
#: Access tokens for assistants that take a static key (Addendum 2): no renewal.
ACCESS_KEY_SECONDS = 90 * DAY_SECONDS
MAX_ACCESS_KEYS = 10
ACCESS_KEY_NAME_CHARS = 60
#: How often the stores drop what can never be used again.
PRUNE_INTERVAL_SECONDS = 3600.0
#: A grant's `last_used_at` is written at most this often, not on every request.
TOUCH_INTERVAL_SECONDS = 60.0

#: Rate limits (Addendum 3): never keyed on a client_id, which every user of a client shares, and
#: authenticated traffic never on the caller's address, which a vendor's users share.
REGISTRATIONS_PER_ADDRESS_PER_HOUR = 300
TOKEN_REQUESTS_PER_GRANT_PER_MINUTE = 30
TOKEN_REQUESTS_PER_ADDRESS_PER_MINUTE = 60
REVOCATIONS_PER_ADDRESS_PER_MINUTE = 60
MCP_REQUESTS_PER_GRANT_PER_MINUTE = 120
#: Addendum 5: per account on the connection page's API; a grant's requests at once.
CONNECT_REQUESTS_PER_ACCOUNT_PER_MINUTE = 30
CONNECT_DECISIONS_PER_ACCOUNT_PER_MINUTE = 10
MCP_CONCURRENT_PER_GRANT = 4

#: Client ID Metadata Documents.
CIMD_TIMEOUT_SECONDS = 5.0
CIMD_MAX_BYTES = 16 * 1024
CIMD_CACHE_SECONDS = DAY_SECONDS
CIMD_FAILURE_CACHE_SECONDS = 60.0
CIMD_CACHE_ENTRIES = 256
CLIENT_NAME_CHARS = 80
MAX_URI_CHARS = 2048

#: Request bodies.
REGISTRATION_BODY_BYTES = 16 * 1024
FORM_BODY_BYTES = 16 * 1024
DECISION_BODY_BYTES = 16 * 1024
#: In-memory codes and tickets, bounded so a flood cannot grow them.
MAX_PENDING_CODES = 4096
MAX_USED_TICKETS = 4096

SCOPE = "sidecode"
#: Every grant made now, either kind; a tool that sends to a coding agent needs it (the person's
#: permission to send to coding agents, for connected apps).
CONSENT_VERSION = 1
