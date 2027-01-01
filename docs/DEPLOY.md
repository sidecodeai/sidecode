# Deploying the gateway

The gateway is the only thing you deploy. Devices dial out to it and apps dial in — the web app it
serves, and the SideCode apps for iPhone, Android, Mac and Windows, which are distributed separately
and connect to a self-hosted gateway as well as to the official one. Neither needs anything
installed on the VPS beyond this stack.

## Prerequisites

- A Linux host with Docker and the Compose plugin.
- A reverse proxy you run and configure yourself. The stack contains no TLS terminator: it only
  publishes the gateway on a host port. Nginx Proxy Manager, Traefik and plain nginx all work; see
  [Reverse proxy](#reverse-proxy).
- A domain whose A or AAAA record points at the host, so that proxy can get a certificate.
- About 512 MB of memory for the gateway, more if you enable the local speech-to-text profile,
  which downloads and runs a Whisper model.

## First deployment

```sh
git clone https://github.com/sidecodeai/sidecode.git && cd sidecode
cp .env.example .env
$EDITOR .env          # set PUBLIC_ORIGIN and RC_PASSWORD
docker compose up -d
docker compose logs -f gateway
```

The first run builds three stages: the web app with `npm ci && npm run build`, the `rc_client` wheel
with `uv build`, and the Python service itself. Expect several minutes. A healthy start logs
`gateway ready` with the origin, the speech-to-text provider and whether push is enabled.

Verify on the host first, straight against the published port:

```sh
curl http://127.0.0.1:8787/api/health
# {"ok":true,"version":"0.1.0","protocol":1,"auth":{"mode":"password","registration_open":false},"devices_online":0}
```

Then point your reverse proxy at that port, following [Reverse proxy](#reverse-proxy), and repeat
the check through the public hostname:

```sh
curl https://rc.example.com/api/health
```

Open the origin in a browser, sign in as `admin` with `RC_PASSWORD`, and add your first device
from **Devices → Add device**.

## Accounts

Everyone who uses the gateway has an account, and an account sees only what it owns: its devices,
the sessions running on them, its pairing codes and its own notifications. Nothing an app receives
crosses that line, and a request naming another account's device or session is answered as if it
did not exist.

`admin` is yours. It exists from the first start, its password is `RC_PASSWORD`, and it is the only
account that can reach **Settings → Users**. It is never stored in the account database, so
changing `RC_PASSWORD` in `.env` and running `docker compose up -d` changes how you sign in; the in-app password change
is refused for `admin` for the same reason. `admin` also cannot be disabled, demoted to a member or
deleted, so a gateway always has one operator.

Everyone else is a `member`. Two ways to make one:

- **Let people register.** **Settings → Users** has a switch that opens `POST /api/register`. A
  fresh gateway starts with it closed, and while it is closed the sign-in screen offers no "Create
  an account" link at all. Open it, let the people who should have an account sign up, close it
  again. Registrations are rate limited to five per minute per address, as logins are.
- **Add them yourself.** **Add user** on the same screen takes a username, a first password and a
  role.

A username is 3 to 32 characters from `a-z`, `0-9`, `.`, `-` and `_`, starting with a letter or a
digit, and is lower-cased, so `Alice` and `alice` are one account. A password is 8 to 128
characters and is stored as a scrypt hash; nothing on the gateway can read it back. Members change
their own password from **Settings → Change password**, and you can reset one from the Users screen
without knowing the old one.

**Disabling** an account signs it out of every browser and phone immediately, and closes its
devices' sockets with close code 4403. The devices stay enrolled and their tokens stay valid, so
enabling the account again brings everything back without re-pairing anything.

**Deleting** an account does what deleting each of its devices would do, and then removes the
account itself: every device token stops working, every session leaves the index, outstanding
pairing codes are dropped, push registrations are deleted and every login session is revoked. It
cannot be undone, and the confirmation names how many devices go with it.

Accounts live in `users.sqlite3` in `DATA_DIR`, next to the other databases, and are part of the
`rc-data` backup below. **After upgrading a gateway that ran before accounts existed**, everything
it already held — every enrolled device, every pairing code, every push registration — belongs to
`admin`, which is the account it effectively had. Nothing needs re-pairing.

## Pairing a device

Two flows reach the same enrolment, and both start at **Devices → Add device**.

**A typed code.** The app mints a pairing code, single use and valid for ten minutes, and shows the
command to run on the host:

```sh
curl -fsSL https://rc.example.com/install.sh | sh -s -- --pair RC-XXXX-XXXX
```

**A scanned code.** The host runs the same installer with no code:

```sh
curl -fsSL https://rc.example.com/install.sh | sh
```

It asks the gateway for a claim token, prints `https://rc.example.com/pair#<token>` as a QR code and
waits. Scanning that code with a SideCode app, or opening the link in a signed-in browser, claims the
token for that user: the gateway mints the ordinary pairing code, hands it to the waiting host and
enrolment continues exactly as it does for a typed code. Claim tokens live in memory only, for ten
minutes. Restarting the gateway forgets them, the host's poll then reads `404` and the installer
says to run the command again. Neither minting a token nor polling for it needs a credential, so
both are bounded: twelve requests a minute per address, three outstanding tokens per address, fifty
for the whole gateway, and two polls parked on one token at a time. The gateway-wide fifty is not a
refusal — reaching it drops the oldest unclaimed token — so no caller can take QR pairing away from
everybody else for a whole ten minutes.

## `.env` reference

Only `PUBLIC_ORIGIN` and `RC_PASSWORD` are required; the gateway refuses to start without them and
names the missing one.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PUBLIC_ORIGIN` | — | **Required.** The exact origin apps use, `scheme://host[:port]`, no path and no trailing slash. Checked against the browser's `Origin` header on cookie-authenticated writes, and baked into the pairing command served at `/install.sh` |
| `RC_PASSWORD` | — | **Required.** The password of the `admin` account. Every other account keeps its own hashed password in `users.sqlite3`. Use a long random value |
| `GATEWAY_PORT` | `8787` | The host port compose publishes the gateway on. Your reverse proxy forwards here |
| `GATEWAY_BIND` | `0.0.0.0` | The host address that port binds to. A proxy running as a container reaches the host over the Docker bridge, so loopback only works when the proxy is on the host network |
| `RC_SECRET` | generated | Signs login tokens. Left empty, one is generated into `DATA_DIR` on first start. Set it explicitly to pin the signing key instead of depending on a file inside the volume |
| `DATA_DIR` | `/data` | Where SQLite databases and generated keys live. Backed by the `rc-data` volume |
| `STT_PROVIDER` | `none` | One of `none`, `openai`, `mimo`, `realtime`. `none` disables voice input, `openai` targets any OpenAI-compatible transcription server, `mimo` targets Xiaomi MiMo, `realtime` keeps a live session over the OpenAI Realtime transcription protocol (OpenAI's `gpt-live-transcribe`, or Alibaba Model Studio's `qwen3-asr-flash-realtime`) — the only one whose words appear as they are said. Any other value stops the gateway at startup |
| `STT_BASE_URL` | `https://api.openai.com/v1` | Base URL. `openai` posts to `{STT_BASE_URL}/audio/transcriptions`, `mimo` to `{STT_BASE_URL}/chat/completions`; `realtime` ignores it |
| `STT_REALTIME_URL` | empty | The `wss://` endpoint of the `realtime` provider, required with it. A query with `intent=transcription` (`wss://api.openai.com/v1/realtime?intent=transcription`) opens OpenAI's transcription session, which takes `STT_MODEL` in the session and the URL as it is; for any other URL the model goes in its query, and a bare URL gets `?model={STT_MODEL}` appended |
| `STT_API_KEY` | empty | Bearer token for that server. Not needed by most local servers |
| `STT_MODEL` | `gpt-transcribe` | Model name the backend expects. The default is OpenAI's model for recorded speech; set it for any other backend |
| `POLISH_BASE_URL` | empty | OpenAI-compatible base URL for dictation polish (A29); the gateway calls `{POLISH_BASE_URL}/models` and `{POLISH_BASE_URL}/chat/completions`. Empty leaves the feature off and the apps show the setting disabled |
| `POLISH_API_KEY` | empty | Bearer token for that provider. Both this and the base URL are needed to enable polish |
| `POLISH_MODELS` | empty | Optional comma-separated allowlist of model ids: it narrows and orders the list the apps offer, stands in for a provider that serves no `/models` or answers it with no model list, and makes `POST /api/polish` refuse any other model with `400` |
| `POLISH_TIMEOUT_SECONDS` | `20` | How long one polish request may take before the gateway answers `502` |
| `POLISH_MAX_OUTPUT_TOKENS` | empty | Optional cap on one polish answer, sent as `max_tokens`. Empty sends none, which suits thinking models, whose reasoning counts against the cap and can use it all before they answer; a whole number above zero bounds what one request may cost. Anything else stops the gateway at startup |
| `BOARD_MODEL` | empty | The model task boards are made by (A62), on the polish provider above; with the provider and this set, `GET /api/config` reports `board.enabled: true`. Empty leaves the feature off |
| `SUMMARY_MODEL` | empty | The model project summaries for connected apps are made by (A74), on the polish provider above; with the provider, this and `MCP_ENABLED`, connected apps have the tool `get_project_summary`: [Project summaries](#project-summaries). Empty leaves the feature off and deletes the summaries at the next start |
| `SUGGEST_MODEL` | empty | The model replies are suggested by (A83), on the polish provider above; with the provider and this set, `GET /api/config` reports `suggestions.enabled: true`: [Suggested replies](#suggested-replies). Empty leaves the feature off |
| `LIVE_ASSISTANT_ENABLED` | `false` | Switches on the experimental voice assistant, which also needs `LIVE_OPENAI_API_KEY`, and `LIVE_ALLOWED_USERS` to name who may use it; these and the other `LIVE_*` settings are described under [Voice assistant](#voice-assistant-experimental) |
| `STT_PROVIDER_NAME` | empty | The name the apps show for the speech provider before dictation through the gateway sends any audio (A65), reported as `stt.provider_name` by `GET /api/config` and `hello`. Plain text of at most 40 characters; a control character or a longer value stops the gateway. Unset, the apps use wording that names no provider: [AI provider names](#ai-provider-names) |
| `POLISH_PROVIDER_NAME` | empty | The same for dictation polish, reported as `polish.provider_name` |
| `BOARD_PROVIDER_NAME` | empty | The same for the task board, reported as `board.provider_name`. Setting, changing or clearing it turns every account's task board off at the next start |
| `SUGGEST_PROVIDER_NAME` | empty | The same for suggested replies, reported as `suggestions.provider_name`. Setting, changing or clearing it turns every account's suggested replies off at the next start |
| `LIVE_PROVIDER_NAME` | empty | The same for the voice assistant, reported as `provider_name` by `GET /api/live/status` |
| `MCP_ENABLED` | `true` | The MCP connector (A71): `/mcp`, its OAuth routes, the `/connect` page's API and Settings › Connected apps. `false` answers all of them `404` and keeps the connections already made, unusable until it is `true` again; it also turns project summaries off. It needs no other setting: [MCP.md](MCP.md) |
| `IOS_MIN_APP_VERSION` | the build's own constant | Overrides the oldest iOS app this gateway supports (`major.minor.patch`, A31). Normally left unset: the constant `IOS_MINIMUM_APP_VERSION` in `rc_gateway/compat.py` is raised in the release that breaks compatibility |
| `IOS_UPDATE_URL` | empty | Where the iPhone app's "Update required" screen sends people, such as the app's App Store page, `https://` only |
| `MACOS_MIN_APP_VERSION` | the build's own constant | Overrides the oldest Mac app this gateway supports (`major.minor.patch`, A45). Normally left unset: the constant `MACOS_MINIMUM_APP_VERSION` in `rc_gateway/compat.py` is raised in the release that breaks the Mac app's compatibility, apart from the iOS one |
| `MACOS_UPDATE_URL` | empty | Where the Mac app's "Update required" screen sends people, such as `https://sidecode.cc/download`, `https://` only |
| `ANDROID_MIN_APP_VERSION` | the build's own constant | Overrides the oldest Android app this gateway supports (`major.minor.patch`, A46). Normally left unset: the constant `ANDROID_MINIMUM_APP_VERSION` in `rc_gateway/compat.py` is raised in the release that breaks the Android app's compatibility |
| `ANDROID_UPDATE_URL` | empty | Where the Android app's "Update required" screen sends people, such as `https://sidecode.cc/download`, `https://` only |
| `WINDOWS_MIN_APP_VERSION` | the build's own constant | Overrides the oldest Windows app this gateway supports (`major.minor.patch`, A46). Normally left unset: the constant `WINDOWS_MINIMUM_APP_VERSION` in `rc_gateway/compat.py` is raised in the release that breaks the Windows app's compatibility |
| `WINDOWS_UPDATE_URL` | empty | Where the Windows app's "Update required" screen sends people, such as `https://sidecode.cc/download`, `https://` only |
| `APNS_TEAM_ID` | empty | Apple developer team id of the iPhone app's publisher; see [Push notifications](#push-notifications) |
| `APNS_KEY_ID` | empty | Key id of the APNs `.p8` signing key |
| `APNS_KEY_PATH` | empty | Path to that `.p8` **inside the container** |
| `APNS_TOPIC` | empty | The app's bundle id |
| `APNS_ENVIRONMENT` | `production` | `production` or `sandbox`. Debug builds register sandbox tokens |
| `WEB_PUSH_CONTACT` | `mailto:admin@example.com` | The VAPID `sub` claim. Set it to enable Web Push; the key pair is generated into `DATA_DIR` on first start. Empty disables Web Push |
| `TRUSTED_PROXIES` | `127.0.0.0/8,::1/128` | Comma-separated CIDR networks whose `X-Forwarded-For` the gateway believes. Must list your proxy's source address as the gateway sees it |
| `LOG_LEVEL` | `info` | `debug`, `info`, `warning` or `error`. Production runs `info`: at `debug` the WebSocket library logs a preview of every frame, which can carry fragments of messages or transcripts |

Five more variables exist for running outside compose and are set by the image: `RC_HOST`
(`0.0.0.0`), `RC_PORT` (`8787`), `WEB_DIST_DIR`, `CLIENT_DIST_DIR` and `CLIENT_INSTALL_SCRIPT`. From
a source checkout they default to the matching directories in the repository, so you rarely set
them; `RC_HOST` and `RC_PORT` are useful when another process already holds 8787.

All four APNs values must be present for APNs to be enabled. An unreadable key path is logged as
`APNs disabled: signing key not found` and the gateway starts anyway.

## Reverse proxy

The stack terminates nothing. It publishes the gateway on `GATEWAY_BIND:GATEWAY_PORT` and you put
your own proxy in front to own the hostname, the certificate and the HTTP to HTTPS redirect.

**Nginx Proxy Manager.** Create a Proxy Host:

| Field | Value |
| --- | --- |
| Domain Names | your public hostname, e.g. `rc.example.com` |
| Scheme | `http` |
| Forward Hostname / IP | the address the proxy can reach the VPS on: the host's IP, `host.docker.internal`, or the Docker bridge gateway (often `172.17.0.1`) when the proxy is itself a container |
| Forward Port | `GATEWAY_PORT`, `8787` by default |
| Websockets Support | **on** — without it `/ws/app`, `/ws/device` and `/ws/stt` never upgrade and nothing streams |
| Block Common Exploits | on, harmless here |
| SSL | request a certificate, then enable **Force SSL** and **HTTP/2 Support** |

In the host's **Advanced** tab add:

```nginx
client_max_body_size 80m;
```

nginx defaults to 1 MB, which is smaller than a single dictated audio upload: the gateway accepts
25 MiB on `/api/stt/transcribe`. 80 MB leaves headroom. Note that it does not bound `session.send`
attachments — the protocol's eight 6 MiB attachments travel as WebSocket frames after the upgrade,
which `client_max_body_size` does not apply to; the gateway caps those itself at 72 MiB.

The gateway pings every WebSocket every 25 seconds, so nginx's default 60 second
`proxy_read_timeout` never fires on an idle session. The MCP connector (A71) needs no setting of its
own: its longest requests, `wait_for_session` and `get_project_summary`, end within 55 seconds.

**Connections.** Every online user holds two WebSockets, a device's `/ws/device` and an app's
`/ws/app`, and the proxy spends two connections on each, one to the client and one to the gateway.
A reverse proxy has its own connection limit per worker, 512 by default in nginx, and its own
open-file limit; raise both as the number of online users grows, then restart the proxy. In nginx:

```nginx
worker_rlimit_nofile 16384;
events {
    worker_connections 4096;
}
```

The gateway's own limit is in `docker-compose.yml`: `ulimits: nofile` 65536. Docker's default soft
limit of 1024 open files caps the connections the gateway can hold, because each online user takes
two sockets and every database call opens its SQLite files; past it, requests fail with
`unable to open database file`.

**Then, in `.env`:**

- Set `PUBLIC_ORIGIN` to the `https://` origin the browser will show, no path and no trailing slash.
  A mismatch down to the scheme or port makes the browser's login return 403.
- Put the proxy's source network in `TRUSTED_PROXIES`, as the gateway sees it. A proxy on the host
  network is loopback or the host address; a containerised proxy arrives from its Docker network
  subnet, which `docker network inspect <network>` prints. `172.16.0.0/12` covers the default bridge
  ranges. Make sure the proxy *replaces* `X-Forwarded-For` rather than appending: a proxy that
  appends lets a caller pick the first element and therefore its own rate-limit bucket. Nginx Proxy
  Manager replaces it.

**Security headers.** The gateway sets them itself on every HTTP response: a content security
policy, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
a permissions policy that keeps the microphone available for the composer, and HSTS whenever
`PUBLIC_ORIGIN` is `https://`. It sends no `Server` banner. Do not add a second, conflicting
content security policy in the proxy; the browser enforces the intersection of both and the app
will break in ways that are hard to read.

**Body limits and caching** are the gateway's job too. `/api/login` accepts 4 KB, the device and
push routes 16 KB, and an audio upload 25 MiB; the SPA shell, the service worker and the manifest
are served `no-store` so a deploy never leaves a stale `index.html` pointing at assets that no
longer exist.

**Any other proxy** needs the same five things: forward to the published port, forward WebSocket
upgrades, raise the body limit, replace `X-Forwarded-For`, and allow two connections per WebSocket
for every socket you expect.

**Plain HTTP** is only appropriate on a LAN, on loopback, or for a local test: the login password
and the bearer token cross the wire in the clear otherwise. Set `PUBLIC_ORIGIN` to the `http://`
address apps will actually use. The device installer refuses a plain-HTTP gateway that is not
loopback or an RFC 1918 address, so a publicly reachable host must be https.

## Terminals pass through (A38)

From 1.5.0 a device row in the apps opens a shell on that machine. The bytes travel inside the two
WebSocket connections the gateway already carries — the device's `/ws/device` and the app's
`/ws/app` — as `terminal.output` and `terminal.input` frames, so a reverse proxy that passes those
sockets passes terminals too: nothing new listens, no port is opened on the host or the VPS, and
the gateway relays the frames without reading or logging their content. Expect a busy shell to
push a few frames a second of up to 16 KiB each on each socket. A device can refuse the capability
with `[terminal] enabled = false` in its `~/.rc-client/config.toml`.

## Lifecycle

```sh
docker compose up -d                      # build if needed, then start
docker compose ps                         # gateway should be "healthy"
docker compose logs -f gateway            # structured JSON to stderr
docker compose restart gateway            # same container: a changed .env needs up -d
docker compose down                       # stop, keep the volumes
docker compose down -v                    # stop and DELETE the volumes
```

Compose rotates the gateway's container log with the `json-file` driver at 10 MB, keeping five
files, so older lines are gone once the files turn over.

**Upgrading.** Pull the new revision, build the image while the running container keeps serving,
and then swap the container once:

```sh
git pull
docker compose build gateway
docker compose up -d --force-recreate gateway
```

One swap, not two. Each swap closes every app and device socket (`1012`) and leaves the gateway
down for the few seconds a start takes. A deploy that runs `up -d` and then recreates the container
again, to pick up a changed `.env` for instance, makes two blackouts, and the second lands on
devices that are reconnecting or have just been asked to update. Building first leaves the old
container serving while the image is made, and one `--force-recreate` takes the new image and a
changed `.env` together (`restart` takes neither). What the apps and devices see across the swap is
described under [What a restart looks like](#what-a-restart-looks-like).

Each of the six databases (with the task board turned on also `boards.sqlite3`, and with project
summaries also `summaries.sqlite3`) applies its own additive migrations when it is opened, so an
existing `DATA_DIR` is brought up to the new schema in place and an upgrade needs no manual step. A
release that adds a database — `preferences.sqlite3` in 1.4.0 — creates it on the first start and
needs no manual step either, and brings no new environment variable with it. The task board's
`boards.sqlite3` (A62) is the exception: it is created on the first start of a gateway whose board
is turned on, which takes `BOARD_MODEL` beside `POLISH_BASE_URL` and `POLISH_API_KEY` (the board
uses the polish provider); without them the gateway creates no such file and keeps no boards.
`summaries.sqlite3` (A74) is another: it is created on the first start with `SUMMARY_MODEL` beside
the same two. Suggested replies (A83) have no file: they are never stored. A release that adds a
column — `devices.update_failed_build` in 1.4.7 (A36), `devices.terminal` in 1.5.0 (A38), the six
Settings columns of `preferences` in 1.7.0 (A41), its permission for suggested replies
(`suggestions`, A83) — is applied the same way. From 1.4.7 the gateway also
brings every connected device to the wheel it serves by itself (A36), so an image update is followed
by the devices updating themselves, one `Updating…` at a time on the device rows. A device is asked
once it has been quiet for two minutes (no session it drives or is attached to has a turn running or
a message queued, A56), and a busy one after ten minutes (A86). A client that follows A86 then takes
the update unless its restart would cut something short, and says by itself when it no longer
would. Claude Code in a terminal and Codex on its shared app-server hold nothing back: they go on
without the client, and the next one takes their turns up. An older client refuses while anything
works, so it is asked at the first instant nothing does, which can take a while on a computer that
always works. After six hours any device is asked. A device whose update fails stays on its old
client and says so until someone retries. Signed-in apps stay signed in: login sessions are recorded
in `auth.sqlite3` rather than in memory, so a restart or an image update no longer signs everyone
out. Expired and revoked rows are pruned at startup, which is logged as `pruned expired login
sessions`.

**Updating the devices.** The gateway serves one client wheel at `/dist/rc_client-latest.whl` and
reports it to the apps as `client` in `GET /api/config`: its version, its SHA-256 and its URL. Every
device reports the build it was installed from, and the gateway asks one whose build differs to fetch
exactly the served build, verify its hash, install it and restart its service. There is nothing to
press for it: a row in **Devices** says nothing about a device that is merely behind. It reads
"Updating…" from the moment the device takes the update until it reconnects on the new build, and
"Update failed · <reason>" if the device reports a failure or does not come back within five minutes.
Only then does its menu offer **Retry update**, which asks the device once more. The gateway needs
nothing beyond the wheel it already serves: rebuild after a `git pull` and the devices follow.

A message or a new session sent while its computer is asked to update, or updates, waits at the
gateway and reaches the computer when it has refused or is back, 60 s later at the most (A86). A
command, a take over or a new terminal waits 15 s at the most, and is then refused with "this device
is updating; try again in a moment". The gateway logs each as `request waited for an update`, with
the device id and how long it waited, and one it had no room for, which is refused at once, as
`request refused: no room to wait for an update`. Neither line has anything of what was sent.

`GET /api/config` omits `client` in exactly one case, a gateway run from a source checkout where no
wheel has been built. No device is then asked to update and **Retry update** has nothing to ask for,
because there is no build to name. The image `docker compose build` produces always carries one.

### What a restart looks like

Under A56 a swap, or any stop that reaches the gateway's own shutdown, costs the apps and the
devices a few seconds of reconnecting and no more:

- The gateway records the devices that were online in `devices.sqlite3`, with the time, as it
  stops. A process that starts within two minutes holds each of them online for 30 s (60 s for one
  that was updating) while it reconnects, so the apps keep showing the devices online, a request
  made in the meantime waits for its device instead of being refused, and a device that does not
  return goes offline as it always did. A crash records nothing, and the next start is cold. The
  record is spent by the start that reads it.
- A device's link that drops while an update it was asked for is running is waited for 60 s, not
  20 s.
- Nothing is written to a device before its `hello_ack`, so a request that was waiting for the
  device is delivered right after it, and a request that was written to a link that has since been
  replaced is answered `timeout` 10 s after the new link's ack, if the device has not answered it
  there, instead of after 60 s.
- Apps that reconnect first and devices that reconnect later no longer leave holes: a subscribe the
  replay buffer cannot serve is answered with the events the device holds (500 events and 1 MiB a
  request, 3 s for the device's answer, two requests at a time per device and one per session), and
  when a device says hello, every subscriber behind it is given what follows its own cursor, page
  after page for a longer gap (five pages and 10 s at most). A gap past those bounds is left to
  `resync`, as before. A subscribe that waits for the device does not hold up its app socket.
  Conversation content passes through memory only; nothing of it is written to `DATA_DIR`.
- At `info` the gateway logs one line for each subscribe that needed something (`session
  subscribed`), for each catch-up after a device hello (`session caught up`) and for each request
  orphaned by a reconnect (`request orphaned by a device reconnect`), with the device id, session id,
  sequence numbers, counts, milliseconds and the outcome (`replayed`, `device_backfilled`, `resync`,
  `fetch_failed`); never a title or any text.

**Backing up.** Everything durable is in the `rc-data` volume: the accounts, login sessions, the
device registry, the session index, push subscriptions, the per-account preferences, the
token-signing secret and the VAPID private key.

```sh
docker run --rm -v sidecode_rc-data:/data -v "$PWD":/backup alpine \
  tar czf /backup/rc-data-$(date +%F).tar.gz -C /data .
```

Check the volume's real name with `docker volume ls` first; Compose prefixes it with the project
directory name. Wiping the volume removes **every account except `admin`**, which is recreated from
`RC_PASSWORD` on the next start, and invalidates every login session **and every device token**:
each device has to be enrolled again with a fresh pairing code, and every Web Push subscription is
orphaned along with the VAPID key.

## Speech to text

Voice input is off until `STT_PROVIDER` names a backend. Four ways to provide one; only the live
one (`realtime`) streams words as they are said — the other three answer whole utterances.
`stt.streaming` in `hello` and `/api/config` tells the apps which (A57): with a whole-utterance
backend an app asks for no partials (`/ws/stt?partials=0`), shows a voice bar while the person
speaks and the whole transcript when they finish, and the gateway has each segment transcribed,
and paid for, once; an app that predates A57 still gets partials faked by re-sending everything
every two seconds. Whichever it is, the provider always detects the language itself: there is no
language setting, the apps offer no choice for dictation the gateway transcribes, and a language
an older app still sends is ignored (A44).

**A hosted OpenAI-compatible provider.** Any server implementing
`POST {STT_BASE_URL}/audio/transcriptions`:

```sh
STT_PROVIDER=openai
STT_BASE_URL=https://api.openai.com/v1
STT_API_KEY=sk-…
STT_MODEL=gpt-transcribe
```

`gpt-transcribe` is the model OpenAI recommends for transcribing recorded speech in the language
it was spoken in, and the default of `STT_MODEL`; its answer lists the language it detected, and
the gateway passes the first on to the app. A server that names the language in `language`
instead is believed too. `whisper-1`, the default before it, is one of the transcription models
OpenAI deprecated, which shut down on 26 February 2027 with `gpt-4o-transcribe`,
`gpt-4o-mini-transcribe` and `gpt-4o-transcribe-diarize`: a gateway that sets `STT_MODEL=whisper-1`
moves to `gpt-transcribe` by setting it, or by leaving it unset.

**MiMo.** Xiaomi MiMo has no transcription endpoint: the gateway sends the utterance as a base64
WAV data URL inside a chat completion and reads the transcript back out of the assistant's reply.

```sh
STT_PROVIDER=mimo
STT_BASE_URL=https://api.xiaomimimo.com/v1
STT_API_KEY=…
STT_MODEL=mimo-v2.5-asr
```

MiMo caps an utterance at 10 MB of base64; the gateway refuses anything larger before it sends the
request, which no recording under the protocol's 120 s limit reaches. The request shape has been
checked only against a fake local server, not against MiMo.

**Live, over the OpenAI Realtime protocol.** The gateway holds one WebSocket to the vendor per
utterance and speaks one of two dialects of the protocol, chosen by `STT_REALTIME_URL`.

OpenAI's own transcription session is chosen by `intent=transcription` in the URL:

```sh
STT_PROVIDER=realtime
STT_REALTIME_URL=wss://api.openai.com/v1/realtime?intent=transcription
STT_MODEL=gpt-live-transcribe   # or gpt-realtime-whisper
STT_API_KEY=sk-…                # an OpenAI API key
```

The model goes in the session's `session.update`, not the URL. OpenAI takes no audio below 24 kHz,
so the gateway resamples the apps' 16 kHz frames to 24 kHz before forwarding them, and neither
model takes server-side turn detection: the words stream in as
`conversation.item.input_audio_transcription.delta` events while the person speaks, and on
`stt.stop` the gateway commits the audio once and waits for that item's `….completed` transcript.
OpenAI names no language, so the final says `auto`.

Every other URL gets the dialect Alibaba Model Studio documents for `qwen3-asr-flash-realtime`: the
gateway forwards each 100 ms frame as `input_audio_buffer.append`, turns every incremental
`conversation.item.input_audio_transcription.text` into `stt.partial` the moment it arrives, and on
`stt.stop` finishes the session, committing the last sentence only when one is still in progress —
server VAD (500 ms of silence ends a sentence) has usually committed it already, and Alibaba answers
a commit on an empty buffer with an error; anything the vendor says while the session is being
finished does not fail the utterance. Long dictations are segmented by that VAD; the sentences are
joined Chinese-style, without spaces between CJK characters. Chinese with English mixed in is what
the model is for.

```sh
STT_PROVIDER=realtime
STT_REALTIME_URL=wss://<workspace-id>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime
STT_MODEL=qwen3-asr-flash-realtime
STT_API_KEY=sk-…          # the Model Studio API key
```

The Singapore region is `ap-southeast-1.maas.aliyuncs.com`; the workspace id and the key come from
the Model Studio console. `POST /api/stt/transcribe` works with this provider for WAV (16 kHz mono
PCM16) and raw PCM uploads only — the live protocol has no decoder behind it — and plays the file
into a session frame by frame. The wire shape follows the dialect Alibaba documents.

**On the VPS.** The compose file carries an optional `stt` service on the internal network, so audio
never leaves the host:

```sh
STT_PROVIDER=openai
STT_BASE_URL=http://stt:8000/v1
STT_MODEL=Systran/faster-distil-whisper-small.en
```

```sh
docker compose --profile local-stt up -d
```

The first request downloads the model into the `stt-models` volume, which takes a while and needs
disk. This profile has not been exercised end to end.

Transcription spends the operator's speech credit, so it is bounded the same way dictation polish
is: an address gets thirty speech requests a minute, counting each upload to `/api/stt/transcribe`
and each `/ws/stt` upgrade but never the partial transcripts inside a live stream, and one account
holds at most eight live streams at once. Both are constants in `rc_gateway/app.py` and
`rc_gateway/ws/stt_ws.py` rather than settings, because a person dictating cannot reach either. A
stream that receives no audio for 90 s is closed, and signing out closes it at once rather than
letting it keep transcribing on a revoked session's behalf.

## Dictation polish

Off until both `POLISH_BASE_URL` and `POLISH_API_KEY` are set. The provider is anything
OpenAI-compatible — OpenAI itself, a proxy, or a local server on the compose network:

```
POLISH_BASE_URL=https://api.openai.com/v1
POLISH_API_KEY=sk-…
# POLISH_MODELS=gpt-4.1-mini,gpt-4.1     # optional: restrict the list the apps offer
```

With them set, `gateway ready` logs the polish provider, `GET /api/config` reports
`polish.enabled: true`, and each user turns the feature on in their own app's Settings — it is off by
default — choosing a model from the provider's list and a strength. What leaves the VPS when they do
is the dictated text plus up to twenty of that conversation's most recent messages as the app shows
them, sent to your provider with the operator's key; the gateway stores nothing from the call. A
provider that is down or slow answers the app with `502`, and the dictation stays as it was spoken;
more than thirty polish requests a minute from one address answer `429`.
A model that writes its reasoning into the answer as `<think>…</think>` has it removed before the
draft reaches the app. An answer that comes back empty is logged as `polish provider returned an
empty answer` with a `reason`: "the model reached its output limit before answering" means the cap,
`POLISH_MAX_OUTPUT_TOKENS` or the provider's own, ran out while the model was still reasoning.
The gateway asks the provider for its model list each time an app's Settings asks for it (requests
a few seconds apart share one fetch), so a model you add upstream is offered the next time Settings
opens; while the provider fails, the apps get the last list it gave.
Only polish and, below, the task board, the project summaries and the suggested replies use this
key: the gateway still runs no agent and holds no agent credential.

## Task board

Off until `BOARD_MODEL` is set beside the polish provider (A62, [ARCHITECTURE.md](ARCHITECTURE.md)
§ "The task board"):

```
BOARD_MODEL=gpt-4.1-mini
```

With it set, `GET /api/config` and every app's `hello` report `board.enabled: true`, and each
account turns the board on in an app, after the app has said what it sends; it is off by default.
From then on, for every conversation an app of that account opened in the last seven days, the
gateway reads the newest rounds from the device after each round ends and when an app opens it,
at most 20,000 characters and never tool output, and sends them with the current board to your
provider with the operator's key. The boards are kept in `DATA_DIR/boards.sqlite3`; turning the
board off deletes an account's boards, and the daily sweep deletes the ones nobody opened for 30
days. Each update writes one `board run` log line, with ids and counts only. Calls are paced: one
per session a minute, four at once per gateway, sixty per account an hour.

## Project summaries

Off until `SUMMARY_MODEL` is set beside the polish provider, with the MCP connector on (A74,
[MCP.md](MCP.md) § "Project summaries", [ARCHITECTURE.md](ARCHITECTURE.md) § "Project summaries"):

```
SUMMARY_MODEL=gpt-4.1-mini
```

With it set, an app a person connected through MCP can ask where a project stands. When one asks,
and at no other time, the gateway reads the conversations of the open sessions in that folder from
the devices, never tool output, and sends them to your provider with the operator's key: each from
its start the first time, and only what is new after that. It keeps one summary per open session in
`DATA_DIR/summaries.sqlite3` and deletes it when the session is closed or archived. It is a tool
like the connector's others, for every account, with nothing to turn on: leave `SUMMARY_MODEL` empty
if the conversations must not go to your provider this way.

What it costs is one model call per 80,000 characters of new conversation, and one more call for a
project's overview. A usual session takes one or two calls the first time and a very long one about
thirty; asked again, only what is new. One account causes at most 600 calls an hour, ten a minute,
and the gateway makes four at once. The calls are plain chat completions with a `temperature` and,
unlike the task board's, no `max_tokens`, so that a model that thinks has room for it. The model
needs a context window of 128,000 tokens or more and answers within 90 seconds; one that refuses the
request, takes longer or stops at a length limit of its own shows as `model_failed`. Each refresh of
a session writes one `session summary` log line and each overview one `project overview` line, with
ids, counts, the tokens the provider reported and the outcome.

## Suggested replies

Off until `SUGGEST_MODEL` is set beside the polish provider (A83, [ARCHITECTURE.md](ARCHITECTURE.md)
§ "Suggested replies"):

```
SUGGEST_MODEL=gpt-4.1-mini
```

With it set, `GET /api/config` and every app's `hello` report `suggestions.enabled: true`, and each
account turns suggested replies on in an app, after the app has said what they send; they are off by
default. From then on, when an app shows a conversation whose agent has finished and waits for a
message, the gateway reads its newest rounds from the device and sends your provider, with the
operator's key, at most four of them and 8,000 characters: the person's messages, the agent's
replies, the names of the tools it ran and its errors, never what a tool was given or its output. What
comes back is one line the person may want to answer with. The app shows it in grey in the empty
message field, and only the person takes it over and sends it. Nothing of it is stored: the gateway
holds the last answer of a conversation in memory, until the conversation goes on, the account turns
the feature off or the gateway restarts.

What it costs is one model call for each state of a conversation an app shows, however many apps
show it and also when nothing is suggested or the answer is empty; a call that fails is made again
when an app next asks. One account causes at most ten calls a minute. The calls are plain chat
completions with a `temperature` and `max_tokens` 1000. The model has ten seconds and those 1000
tokens for its answer, its reasoning included, so a small, fast one suits best. One that refuses the
request, takes longer or is cut off suggests nothing, and the apps show no error: look in the log.
Each time the gateway has to look further than what it holds itself, it writes one `suggestion run`
line, with ids, counts, the tokens the provider reported and the outcome.

## Voice assistant (experimental)

A voice assistant in the web app and in the apps ([LIVE_ASSISTANT.md](LIVE_ASSISTANT.md)) that tells
an account what its sessions are doing and drafts messages to them. The gateway holds the one
WebSocket to OpenAI's Live API with a key of its own, so no client ever sees the key. It is off
until the first two settings below are set, and no account may use it until `LIVE_ALLOWED_USERS`
names it:

```
LIVE_ASSISTANT_ENABLED=true
LIVE_OPENAI_API_KEY=sk-…        # a key made for this gateway; set its spend limit in OpenAI's console
LIVE_ALLOWED_USERS=admin        # comma-separated usernames; empty means nobody
```

Every open call is a session OpenAI bills to that key, silence included, whoever is calling.
`LIVE_MAX_CONCURRENT_CALLS` (`2`) caps the calls open at once on the whole gateway,
`LIVE_MAX_CALL_SECONDS` (`1200`) caps one call and `LIVE_IDLE_TIMEOUT_SECONDS` (`90`) hangs up a call
nobody is speaking in; silence is billed to your key, and a phone keeps a call going with the screen
locked, so a call forgotten in a pocket lasts until that timeout ends it: lower it rather than
raise it. `LIVE_DAILY_SECONDS` (`7200`) caps an account's call time per UTC day, counted in memory
so that a restart starts the day afresh, and `LIVE_COOLDOWN_SECONDS` (`10`) is the pause before it
may call again. While a call is open the microphone's audio goes to OpenAI, and so does
what the assistant's tools return when it asks for it: session titles, project folders, pending
decisions and a short excerpt of a session's latest messages. The gateway stores none of it. What
leaves the gateway and the rest of the settings are in the document above and in `.env.example`.

The reverse proxy needs nothing new: `/ws/live` is under `/ws/`, so the Websockets Support that
`/ws/app` needs covers it, for the apps as well as the web app. The apps need no setting of their
own: they read `GET /api/live/status`, so a gateway with the feature off shows no trace of it in an
app, and an app asks the person's permission before the first call on any gateway, yours included,
and keeps the conversations on its device.

## AI provider names

Before an AI feature sends anything, each app names the provider that receives it (A65): the
speech provider for dictation the gateway transcribes, and the providers of dictation polish, the
task board, the suggested replies and the voice assistant. The operator gives the names:

```
STT_PROVIDER_NAME=Example AI
POLISH_PROVIDER_NAME=Example AI
BOARD_PROVIDER_NAME=Example AI
SUGGEST_PROVIDER_NAME=Example AI
LIVE_PROVIDER_NAME=Example AI
```

Each is plain text of at most 40 characters, trimmed: a control or other invisible character, or a
longer value, stops the gateway at startup with the variable's name. `GET /api/config` and every
app's `hello` report the first four as `stt.provider_name`, `polish.provider_name`,
`board.provider_name` and `suggestions.provider_name`, and `GET /api/live/status` reports the last
as `provider_name`. A name that is not set is left out, and the apps then use wording that names no
provider. A gateway may leave every name unset and offers its features as before.

A person turns the task board on after their app has named the board's provider, so the gateway
records the `BOARD_PROVIDER_NAME` those permissions were given under, in
`DATA_DIR/preferences.sqlite3`. A start under another name, setting it for the first time or
clearing it included, turns every account's task board off before it serves anyone, the way each
person turning it off would: the preference is written and the account's apps read it when they
connect. Every board is deleted with them, also from a `boards.sqlite3` that no running board
keeps. It logs `task boards turned off for a new provider` with the number of `accounts` it turned
off, and each person decides again under the new name. A gateway that never set a name and still
sets none keeps every board.

Suggested replies are turned on the same way, and the `SUGGEST_PROVIDER_NAME` they were turned on
under is recorded beside the board's. A start under another name turns every account's suggested
replies off before it serves anyone, whether or not the gateway still suggests any, and logs
`suggested replies turned off for a new provider` with the number of `accounts`. There is nothing
to delete with them. The two names stand apart: changing one leaves the permissions given under
the other as they are.

## App compatibility

The web app is served by the gateway, so it can never be older than the gateway. The SideCode apps
are installed on their own, so the gateway says which is the oldest build of each it still works
with. For the iPhone app that is
(`apps.ios.minimum_version` in `GET /api/health`, `GET /api/config` and `hello`, A31), and an app
below that shows a full-screen "Update required" with its own version, the minimum, a button to
`IOS_UPDATE_URL` and Sign out — nothing else until it is updated. The minimum is a constant in the
gateway's source, `IOS_MINIMUM_APP_VERSION` in `rc_gateway/compat.py`, raised in the same release
that stops supporting older apps and left alone for additive changes; `IOS_MIN_APP_VERSION` overrides
it for one deployment when needed. A self-hosted gateway normally leaves all four minimums at the
release's constants, which follow the apps' public releases; set the `*_UPDATE_URL` variables only
if you want the "Update required" screen to offer a button. The Mac app is installed on its own too and reads its own entry, `apps.macos`
(A45), which works the same way with its own constant `MACOS_MINIMUM_APP_VERSION`, override
`MACOS_MIN_APP_VERSION` and button `MACOS_UPDATE_URL`, and so do the Android and Windows apps with
`apps.android` and `apps.windows` (A46): `ANDROID_MINIMUM_APP_VERSION` and
`WINDOWS_MINIMUM_APP_VERSION`, overrides `ANDROID_MIN_APP_VERSION` and `WINDOWS_MIN_APP_VERSION`,
buttons `ANDROID_UPDATE_URL` and `WINDOWS_UPDATE_URL`. The four minimums move separately, so a
release raises only the one whose older builds it stops supporting.

## Push notifications

**Web Push.** Set `WEB_PUSH_CONTACT` to a `mailto:` address. The VAPID key pair is generated into
`DATA_DIR` on first start, and `GET /api/push/web/vapid` serves the public key to the browser. With
the variable empty, that endpoint returns 503 and the web app hides the notification toggle. Keep
`vapid_private.pem` in your backups: replacing it invalidates every existing browser subscription.

**Which apps a self-hosted gateway can notify.** Web Push works for every browser that uses your
gateway, because the gateway signs it with its own VAPID key. The SideCode iPhone app is reached
only through APNs, which needs the app publisher's signing key for its bundle id; that key is not
distributed, so a self-hosted gateway leaves `APNS_*` empty, reports `apns_enabled: false`, and the
iPhone app alerts only while it is running and connected.
The Android, Mac and Windows apps have no push channel on any gateway: they post their own
notifications from their live connection. The APNs settings below are for an operator who holds
the key for the bundle id the app was built with.

**APNs.** Create an APNs auth key in the Apple developer portal, mount the `.p8` into the container
read-only, and set all four `APNS_*` values. The mount is commented out in `docker-compose.yml`:

```yaml
    volumes:
      - rc-data:/data
      - ./secrets/AuthKey.p8:/run/secrets/apns/AuthKey.p8:ro
```

with `APNS_KEY_PATH=/run/secrets/apns/AuthKey.p8`. The file must be readable by uid 10001, the
unprivileged user the image runs as. Use `APNS_ENVIRONMENT=sandbox` while testing a debug build.


## Health checks

`GET /api/health` is unauthenticated and returns the version, the protocol version, the auth mode,
whether registration is open and the number of online devices. The gateway container polls it every 30 seconds, so `docker
compose ps` reports `healthy` only when the service really answers. Note that every route is
declared `GET`-only: a `HEAD` request returns 405, which matters if your external monitor defaults
to `HEAD`.

## Troubleshooting

| Symptom | Log line or check | Cause and fix |
| --- | --- | --- |
| Container exits immediately | `rc-gateway: PUBLIC_ORIGIN is required…` | `.env` is missing, unreadable, or the variable is empty |
| Container exits immediately | `rc-gateway: DATA_DIR /data is not writable` | The volume is owned by the wrong uid; the image runs as 10001 |
| Login works in the app, fails in the browser | 403 on `/api/login` | `PUBLIC_ORIGIN` does not match the origin the browser actually used, down to scheme and port |
| Login returns 429 | `login rate limited` | Five attempts per minute per IP. Wait, and check `TRUSTED_PROXIES` if everyone shares one bucket |
| Login returns 400 with no message | none | The account is part of the credential: a body without a `username` is refused. Every app sends one |
| Login returns 403 for one person only | none | That account is disabled. Enable it from **Settings → Users** |
| Someone sees no "Create an account" link | `GET /api/health` shows `auth.registration_open: false` | Registration is closed. Open it from **Settings → Users**, or add the account yourself |
| A member's device keeps reconnecting and being closed | `device upgrade refused: the owning account is not active` | Its owner is disabled. The token is still valid; enabling the account restores the device |
| The hostname does not answer | `curl http://127.0.0.1:8787/api/health` on the host | If that works, the fault is in your reverse proxy: wrong forward host or port, or the container cannot reach `GATEWAY_BIND` |
| Devices or apps fail to connect once many users are online | `unable to open database file`, or nginx's `worker_connections are not enough` | The gateway reached its open-file limit or the proxy its connection limit; check `ulimits: nofile` in `docker-compose.yml` and `worker_connections` in [Reverse proxy](#reverse-proxy) |
| Everything loads but nothing streams | no `app connected` line | Websockets Support is off in the proxy host, so the `/ws/*` upgrade never reaches the gateway |
| Install one-liner 404s | `install script missing` | The image was built with `--target gateway` instead of `release`; rebuild with `docker compose build` |
| Device never appears | `device connected` absent | The daemon cannot reach the origin, or its token was revoked. Check `rc-client status` on the machine |
| A new device brings in old terminal sessions | none | Expected: a freshly enrolled machine mirrors its recent Claude and Codex transcripts, capped at 50 sessions from the last 14 days. Narrow it with `[mirror] max_sessions` and `max_age_days` in the device's `config.toml`, described in `docs/CLIENT.md` |
| Device flaps | `device disconnected` every few minutes | The proxy is timing out idle WebSockets; the gateway pings every 25 s, so allow at least 60 s. nginx's 60 s default is enough |
| Sessions listed but every action fails | `device_offline` replies | The daemon is not connected; the index still shows its last known summaries |
| Voice button missing | `GET /api/config` shows `stt.enabled: false` | `STT_PROVIDER` is `none` |
| Connected apps have no `get_project_summary` | `gateway ready` says `summaries: false` | `SUMMARY_MODEL`, `POLISH_BASE_URL` or `POLISH_API_KEY` is empty, or `MCP_ENABLED` is `false`. When it says `true`, the assistant still has the list of tools it read before: refresh or connect it again |
| Project summaries stay `behind` with `model_failed` | `summary model refused the request` with `status`, `summary model unreachable`, or `summary model took too long`; or a `session summary` or `project overview` line with `outcome: cut_off` | Wrong `SUMMARY_MODEL`, or the provider refuses, is down or needs more than 90 seconds; with `cut_off`, the model reached its own limit on an answer's length. § "Project summaries" says what a model must take. The session, or the project's overview, is tried again after 1, 5 and then 30 minutes, when asked for |
| No app offers suggested replies | `gateway ready` says `suggestions: false` | `SUGGEST_MODEL`, `POLISH_BASE_URL` or `POLISH_API_KEY` is empty |
| Suggested replies are on, and none ever appears | `suggestion model refused the request` with `status`, `suggestion model unreachable` or `suggestion model took too long`; or `suggestion run` lines whose `outcome` is `model_failed` or `invalid_output` | Wrong `SUGGEST_MODEL`, or the provider refuses or is down, or the model does not finish in ten seconds and 1000 output tokens, most often because it thinks first: take a small, fast one. The outcomes `none` and `not_waiting` are no fault: the agent waits for a value only the person knows, or the conversation does not wait for a message. `none` most of the time is the model's doing: a better one guesses nearly always |
| Upload rejected with 413 | nginx returns it before the gateway logs anything | `client_max_body_size` is still at nginx's 1 MB default; set it to `80m` in the proxy host's Advanced tab |
| Dictation fails mid-utterance | `stt backend unreachable` or `stt backend rejected the request` | Wrong `STT_BASE_URL`, missing `STT_API_KEY`, or an unknown `STT_MODEL` |
| Dictation refused with `too_many_requests` | `stt upgrade rate limited` or `transcription rate limited` | Thirty speech requests a minute per address, or eight live streams for one account. Check `TRUSTED_PROXIES` if everyone shares one bucket |
| A large attachment is refused with `too_large` | `large forward refused: no room in the in-flight budget` | An app or a computer from before A78 (1.26.0 and older) has its files inside the message, and another such message is still being written to its device: one of 64 MiB at a time. Retry, or update the app and the computer, which send files in pieces (A78) |
| A file that is sent waits for long | nothing | The app goes on by itself. The computer is asleep or offline, its line is slow, or 256 MiB of pieces are on their way through the gateway at once (`rc_gateway/budget.py`) |
| An app socket closes with 4009 | `app socket replaced: account at the connection cap` | That account has more than eight `/ws/app` sockets open. Usually a tab left open on every device; the oldest is closed and the app reconnects |
| Subscribing to notifications returns 409 | `web push subscription refused: the endpoint belongs to another account` | The browser or phone was registered by a different account and never unsubscribed. Sign in as that account and unsubscribe, or wait for its login session to expire |
| Browser notifications never arrive | `web push delivery failed` | Subscriptions were created against a different VAPID key; unsubscribe and subscribe again |
| iPhone notifications never arrive | `GET /api/config` shows `push.apns_enabled: false` | Expected on a self-hosted gateway without the app publisher's APNs key (see [Push notifications](#push-notifications)). With a key, `apns delivery abandoned` means a wrong topic, wrong environment, or an expired key |
| Every app is signed out at once | check `docker volume ls` and `.env` | Sessions live in `auth.sqlite3` and survive a restart, so this means either `RC_SECRET` changed, which invalidates tokens but leaves devices enrolled, or the volume was replaced, which also drops every device token |

Gateway logs are structured JSON on stderr and never contain tokens, passwords, pairing codes,
prompt text or tool output at `info`. `LOG_LEVEL=debug` is for local diagnosis only: the
WebSocket library then logs a preview of every frame, which can include fragments of messages
or transcripts.
