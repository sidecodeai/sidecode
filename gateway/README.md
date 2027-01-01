# rc_gateway

The SideCode gateway. It is the only component apps and devices talk to: it authenticates
users, enrolls devices, routes requests between apps and devices, keeps a session index and a
bounded replay buffer, proxies speech-to-text, sends push notifications and serves the web UI plus
the client installer.

Wire protocol: `protocol/PROTOCOL.md` (frozen). The gateway implements §1, §2, §5, §6 and §8.

## Run from source

```sh
cd gateway
uv sync
uv run rc-gateway
```

Configuration comes from the repository root `.env` (see `.env.example`); `python-dotenv` loads it
when the gateway runs from a source checkout. `PUBLIC_ORIGIN` and `RC_PASSWORD` are required and the
process exits with a one-line message when either is missing. Everything else has a default.

The server listens on `RC_HOST:RC_PORT` (`0.0.0.0:8787`). It serves `web/dist` at `/` with an SPA
fallback; when that directory has not been built it serves a small placeholder page instead of
failing, so the API stays usable during development.

## State in `DATA_DIR`

SQLite files, each created 0600 in a directory created 0700, alongside the generated
`session_secret` and `vapid_private.pem`:

| File | Contents |
| --- | --- |
| `auth.sqlite3` | issued logins (`jti`, username, expiry, revocation), so a restart does not sign everyone out; and the MCP connector's tables (A71): `mcp_grants` (one per account and connected app, or per access token a person made: its kind, name, host, whether it is verified, the consent version, when it was connected, last used and, for an access token, expires) and `mcp_tokens` (the SHA-256 of each access, refresh and personal access token, never the token). A client registered with Dynamic Client Registration is stored nowhere: its id is signed and carries its own metadata |
| `devices.sqlite3` | enrolled devices and pairing codes, as hashes only; between a clean stop and the next start, the ids of the devices that were online (A56) |
| `sessions.sqlite3` | the last known summary of every agent session, and the gateway's own `unseen` mark on it (A47) |
| `push.sqlite3` | Web Push subscriptions, APNs tokens and the delivery journal, badge-only deliveries included |
| `boards.sqlite3` | only on a gateway that keeps task boards (A62): one board per session an app opened with the account's `task_board` on, its items, the cursors and time of its last update, when it was last opened and its back-off, and one revision counter for all boards; never the conversation it was made from. A board is deleted with its session, its device or its account, when the account turns the board off, and after 30 days unopened unless an app is watching it |
| `summaries.sqlite3` | only on a gateway that makes project summaries for connected apps (A74): one summary per open session a connected app asked about, with its cursors, when it was made and its back-off, never the conversation it was made from. A summary is deleted with its session (closed or archived as well as removed), its device or its account, 15 minutes after nothing holds its session any more or at the next start if that comes first, and at the start of a gateway that makes none |

Schema changes are applied in place when a store opens: `rc_gateway/migrations.py` compares each
table against the columns added since its first release and issues the missing `ALTER TABLE`
statements. `CREATE TABLE IF NOT EXISTS` alone would silently skip an existing database, so a
column added to one of those statements must also be declared in that store's `MIGRATIONS`.

Wiping the volume signs every app out and invalidates every device token, whatever `RC_SECRET` is
set to, because a token is only honoured while its record is present here.

## Test and lint

```sh
cd gateway
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -q
```

The tests exercise the real ASGI app through Starlette's `TestClient`, including WebSockets. They
never reach the network: the STT backend, the Live API, Web Push and APNs senders are injected fakes,
and so is the host of an MCP client's metadata document. The MCP tools are driven by the MCP SDK's
own client over an in-process transport.

## Layout

| Path | Contents |
| --- | --- |
| `rc_gateway/config.py` | environment configuration, generated secrets, fail-fast validation |
| `rc_gateway/auth.py`, `origins.py`, `ratelimit.py`, `security.py` | authentication and CSRF surface |
| `rc_gateway/auth_store.py`, `session_registry.py` | issued logins, durable in `auth.sqlite3` |
| `rc_gateway/devices.py` | pairing codes and device tokens (hashed, single use) |
| `rc_gateway/index.py` | SQLite session index |
| `rc_gateway/unseen.py` | when a session carries the A47 mark: set on working to waiting, shown only while the session is open and held, and what clears it |
| `rc_gateway/activity/` | the one line on what each session is doing (A73): read from its events, worded and masked for a list, kept in memory, and laid over the sessions apps are sent (`docs/ARCHITECTURE.md` § "What a session is doing, in one line") |
| `rc_gateway/migrations.py` | additive column migrations applied when a store opens |
| `rc_gateway/hub.py`, `connections.py`, `replay.py` | WebSocket routing core |
| `rc_gateway/catchup.py` | what the hub fetches from a device that the gateway lacks: the bounded request, the gate that limits fetches per session and device, and the hold that keeps live events behind a fetch (A56) |
| `rc_gateway/auto_update.py` | when a device behind the served wheel is asked to update: once it has been quiet for two minutes, after ten minutes although it is busy, and again as soon as it says that it is free (A36, A56, A86) |
| `rc_gateway/update_hold.py` | the requests that start work on a device, held while it is asked to update and while it does: how long each may wait, how much may, and what a close takes out (A86) |
| `rc_gateway/routes/` | HTTP endpoints |
| `rc_gateway/ws/` | `/ws/device`, `/ws/app`, `/ws/stt` |
| `rc_gateway/uploads.py` | authenticates and bounds an upload before its body is read |
| `rc_gateway/push*.py`, `apns.py` | Web Push and APNs |
| `rc_gateway/badge.py` | the A47 badge-only APNs push, sent once an account's count has been still for 3 s |
| `rc_gateway/stt.py` | OpenAI-compatible transcription client |
| `rc_gateway/provider_names.py` | the name the apps show for each AI feature's provider (A65), read from `*_PROVIDER_NAME` and reported in `GET /api/config`, `hello` and `GET /api/live/status` |
| `rc_gateway/live/` | the experimental voice assistant: `WS /ws/live`, the one WebSocket to the Live API, its tools, limits and policy (`docs/LIVE_ASSISTANT.md`) |
| `rc_gateway/mcp/` | the MCP connector (A71): the OAuth 2.1 authorization server on the gateway's accounts (discovery documents, client metadata documents and registration, the connection page's API, tokens), the Streamable HTTP MCP server at `/mcp` and its tools; `MCP_ENABLED=false` answers its paths with 404 |
| `rc_gateway/signins.py` | signing an account out everywhere: its login sessions and its connected apps |
| `rc_gateway/board/` | the task board (A62): `board.get` and `board.refresh`, the boards followed for seven days, the updates that read a session's history from its device and ask the operator's model, their pacing and policy, `boards.sqlite3`, and every account's board turned off when `BOARD_PROVIDER_NAME` changes (A65) (`docs/ARCHITECTURE.md` § "The task board") |
| `rc_gateway/summaries/` | project summaries for connected apps (A74): which sessions a folder's project has, reading each one's history forwards from its cursor in parts, the summaries and overviews a model writes, whose the deployment's policy says, one piece of work per project that its callers share, the limits and `summaries.sqlite3`; its tool is `mcp/tools/projects.py` (`docs/ARCHITECTURE.md` § "Project summaries") |
| `rc_gateway/suggestions/` | suggested replies (A83): `suggestion.get`, whether a session waits for the person's message, its newest four rounds read from the device, back to the person's last words, what the model is told and how its answer is checked, the answers held in memory for a session's state, one call at a time per session and ten a minute per account, counted before the device is read, and at most eight requests waiting per socket |
| `rc_gateway/ai_permissions.py` | turning an account permission (`task_board`, `suggestions`) off for every account when the gateway starts under another name of its provider (A65) |

## Docker

`gateway/Dockerfile` builds from the **repository root** as context, because the image carries three
artefacts from sibling directories: the built web app, the `rc_client` wheel the installer
downloads, and `client/install.sh`. The root `.dockerignore` keeps that context small.

| Target | Contents |
| --- | --- |
| `gateway` | the Python service alone; useful for testing the image without the other components |
| `release` | the default: adds `web/dist`, the client wheel and the installer |

```sh
docker build -f gateway/Dockerfile --target gateway -t rc-gateway .   # from the repo root
docker compose up -d                                                   # the whole stack
```

Compose reads the repository root `.env` and publishes the gateway on `GATEWAY_BIND:GATEWAY_PORT`;
it ships no TLS terminator, so the operator's own reverse proxy owns the public hostname. The
gateway sets its security headers itself, in `rc_gateway/headers.py`. See `.env.example` for every
setting and `docs/DEPLOY.md` for the proxy configuration.

Code lifted from cc-remote is credited in `THIRD_PARTY_NOTICES.md`.
