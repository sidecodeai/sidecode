# The web app

A static single-page app the gateway serves from `web/dist`. React 19, Vite, TypeScript, and
hand-written CSS with no framework. It talks only to the gateway and follows
`protocol/PROTOCOL.md` exactly.

## Screens

| Route | What it does |
| --- | --- |
| `/` | Decides where an open lands and goes there; the `*` fallback does the same |
| `/login` | Username and password sign-in against the gateway, and **Create an account** when the gateway takes registrations (A24) |
| `/devices` | Device list: a computer glyph, the name, a status line of online state, platform, session count and reach, the agents as logos, and — only while an update runs or has failed — "Updating…" or "Update failed · <reason>"; the row itself opens a terminal on the device (A38), and its menu has Rename, **Retry update** on a failed one, **Show quota**, which is the device's page, and Revoke; **Add device** with the line on where messages go (A65), the copyable one-liner, the pairing code, its expiry, live handshake steps, and the scan flow beside them |
| `/devices/:deviceId` | One device: the machine's own facts, with the architecture the row drops and a hostname that is not the name, then a card per agent it found, how each is signed in, and what is left of each rate-limit window (A33) |
| `/devices/:deviceId/terminal` | A shell on the device (A38, § "A device row opens a terminal") |
| `/pair` | Claims the token a host printed as a QR code and shows the same handshake (A23) |
| `/connect` | The page an app sends the browser to when it connects to the account through MCP (A71), one light card that asks Allow or Cancel and sends the browser back to the app; signed out, the login card comes back to it with the app's query unchanged (§ "Connecting an app through MCP (A71)") |
| `/sessions` | Every session across every device, in the list the chat sidebar draws, with room for each session's path and for **Close** on its row: one collapsible group per device, its active rows and then its own collapsed **Archive**, under a search, a status filter, an agent filter and a device filter, with **New session** at the head of the page; a row's More, or a right-click on it, offers **Rename** (A55) and **Close session** |
| `/sessions/new` | A new session, beside the chat sidebar: where it runs, the agent and the first message; `?device=` names the computer (§ "The new session page") |
| `/sessions/:deviceId/:sessionId` | A conversation: the chat sidebar, a floating header, the transcript and the composer; the title renames the session (A55), and "…" says where it runs and closes it |
| `/settings`, `/settings/<section>` | Settings (`docs/DESIGN.md` § "The Settings screen"), one page of sections, each at its own address: **General** (`general`: Reading — language, timeline detail, the task board (A62); While you're away — Notify me, "Resume after the limit resets", A35), **Voice** (`voice`: Dictation, the permission to send the audio to the gateway's speech service; polish and its model and strength; the voice assistant — A44, A65), **Connected apps** (`connected-apps`, A71: only where the gateway serves the list — the apps connected through MCP and the access tokens, each with Disconnect, then Create access token) and **Account** (`account`: the identity header — initials, name, `role · connection dot · host` — then Sign-in: Change password for every account but `admin`; then, under no caption, Users for the admin role and Sign out, which asks first). Wider than 760 px a nav of the sections sits beside the one on show, with the footer caption under it — the gateway and protocol versions — and `/settings` shows General; at 760 px and below `/settings` is the list of sections, which a section replaces, with a way back. An address that names no section of the gateway leads to `/settings` |
| `/users` | The admin's accounts screen: the registration switch, one row per account, Reset password / Disable / Delete, and **Add user** (A24). A member who types it lands on Sessions |

## Commands

```sh
cd web && npm ci
```

| Command | What it does |
| --- | --- |
| `npm run dev` | Vite on 5173, proxying `/api` and `/ws` to `http://127.0.0.1:8787` |
| `npm run dev:mock` | The same server plus the bundled mock gateway. Sign in as `admin` / `dev`, or as the member `alice` / `devdevdev`. `RC_MOCK_STT=batch` answers as a gateway whose speech backend transcribes the recording afterwards (`stt.streaming: false`, A57), so batch dictation can be watched. `RC_MOCK_MCP=off` answers as a gateway whose MCP connector is off (A71): its routes are 404 and Settings has no Connected apps. `RC_MOCK_ARCHIVE=500` puts that many more conversations into the Archive of the mock's Mac, each title beginning with the row's number |
| `npm run mock` | Only the mock gateway, on 8787 |
| `npm run build` | Typecheck, then build to `web/dist` |
| `npm test` | Vitest |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run lint` | ESLint, flat config |

`RC_GATEWAY=http://host:port npm run dev` points the proxy somewhere else.

## The mock gateway

`mock/server.ts` implements the app-facing half of the protocol — the HTTP API, `WS /ws/app` and `WS
/ws/stt` — so the whole UI can be developed with no gateway and no device. Its development data is
three devices and twenty-six sessions, in `mock/fixtures.ts` and `mock/requests.ts`. Two of the
devices are online: `mac-studio-office`, a Mac with a terminal and all five agents, and
`ci-runner-01`, a Linux machine on an older client. The third, `macbook-air`, is asleep, with two
sessions as its lid closed on them, one in the middle of a turn; anything that has to ask it is
answered `device_offline`. The unit tests know the first two alone, with twenty-two sessions. For
the running mock `mock/dataset.ts` adds the laptop, and on the Mac two sessions that each wait at
two requests at once, all of which reach further than their title: in "Run the web tests in a
browser" Codex asks for the network and a folder, and for a change that comes with leave to write to
a whole folder; in "Track down the login failures" Claude Code asks for a command outside its
sandbox and for a call of a connected tool. The twenty-two cover running, needs-approval,
needs-input, errored, idle, paused by the usage limit, terminal-controlled, shared through the
Claude channel, shared through the Codex daemon, Codex, terminal sessions on a device that has
neither the shim nor the Codex daemon, three sessions whose CLI exited (`control: "none"`) and two
archived by hand, spread over both devices so that both groups have both halves of an Archive under
them. Between them they show every ring round a mark, which is what the status filter goes by. The
Mac advertises all five agents (A25, A26, A64), the three newest copied from
`protocol/fixtures/objects/agent.grok.json`, `agent.pi.json` and `agent.antigravity.json`, which
`tests/agents.test.tsx` asserts they still equal, and has a session of each but Antigravity: among
them a Grok Build session a terminal holds inside Grok's leader, which the device has joined
(`control: "shared"`, A28), a second Grok Build session an app started, so its command list can
actually be opened, and a pi session on the `on-request` permission mode its extension enforces. The
CI runner has a Grok Build agent whose leader mode is off (`attach_ready: false`) and a terminal
Grok session under it, which is where the leader hint renders. `ses-limit` is the A35 scenario: a
Claude Code turn that ran into the five-hour window, so its history ends with the vendor's sentence
as an `error`, a `turn_completed` carrying `limit`, and the `resume {scheduled}` the device wrote,
and its summary carries the pending `Session.resume` the notice over the composer reads. Change and
Cancel there reach `session.resume_set` and `session.resume_cancel`, which the mock answers with the
session and a fresh `resume` row; a message sent into that session cancels the resume the way §6.3
says a device does. `GET` and `PATCH /api/preferences` are served per account, `hello` carries
`preferences`, and a `PATCH` fans `preferences.updated` out to every app socket of the account, so
two browser tabs signed in as the same person follow each other. Every session's line of activity
(A73) is read out of its events as the gateway reads it (`mock/activity.ts`, its words in
`mock/activityText.ts`): it is laid over every summary, and sent in a `session.activity` frame of
its own, at once when an agent asks or its turn ends and otherwise at most every two seconds.
Opening the running session plays a scripted turn: streamed thinking, streamed Markdown, steps with
live output, a failing shell run, two diffs, an approval and a question. Allowing the one and
answering the other plays it through to its end. Every remote session in the mock plays that whole
turn for a message sent to it, a new session's included (`mock/turns.ts`): the approval, then the
question, then the end, which a refusal comes to at once, and only the end takes the next queued
message; Stop, or a send with `mode: "interrupt"`, cancels whatever of the turn is still on its way
and closes what it had open as a device does (`mock/leftOpen.ts`): a card expires, a running call is
cancelled, a text ends where it was. Where two requests wait at once, allowing one runs its call and
leaves the turn, the last decision ends it, and Codex's "Stop the turn" ends it at once. The shared
session plays the A10 path end to end: a send while the terminal is idle is injected at once and
answers with a relayed Allow/Deny approval, a send during that turn is held as a queue entry and
becomes a bubble only when the turn ends and the CLI takes it (A19), and `session.set`,
`session.stop` and `session.takeover` answer with the errors the contract specifies. Its history
also carries a question the terminal answered first, so its line reads "Answered in the terminal"
(A20). The shared Codex session plays the A11 path: it opens on a turn the terminal started, a send
steers that turn (`accepted: "steered"`), `session.set` applies, Stop interrupts, and a command
approval offers all four daemon decisions. Its history carries a request the TUI answered first, so
its line reads "Answered in the terminal". What Codex runs has the title and the input a device
gives it, the whole call of the shell it is handed to (`mock/shellCall.ts`), in every session of
Codex. Every approval offers what a real device offers for it, in the device's own words
(`mock/approvalOptions.ts`), which is what the web has Chinese for. A send is answered at once and
the `user_message` echoed 400 ms later under the request id, the way a device behaves (A12), so the
pending bubble is visible in development; a message queued during a turn is dequeued when that turn
ends and keeps its id, while a turn the mock starts itself, such as a `first_message`, mints its own
block id and exercises the app's fallback. Queues follow the device's A43 rule (`mock/queue.ts`):
`ts` order with no two entries alike, a send carrying `queue_ts` held under it, anything else at the
end, an `attachments` count on an entry sent with files, `bad_request` for a malformed `queue_ts`,
and `not_found` from `session.queue_remove` for an id the mock no longer holds. `ses-vite`, which
waits on an approval and so queues every send, starts with three queued messages, the middle one
with two files, so Up next, its list and an edit can be tried at once. `session.set` with a `title`
is the A55 rename (`mock/rename.ts`): the name is normalised as §6.3 says (control, format,
surrogate, line and paragraph separator characters become spaces, the emoji joiners U+200C and
U+200D excepted), answered at once when it is the one the session holds, and otherwise kept — a
Claude name that another live Claude session on the device has gets a ` (2)`, so the reply's title
differs from the request — after the 1.5 s the device needs to type it into a terminal it is
attached to. Both refusals come from state, as on a real device, and never from the name that is
typed: `unsupported` from "Nightly perf sweep" and "Refactor relay routing" (a live Claude the
device cannot reach), "Bisect the ingest regression" (Codex with no daemon), "Drop the legacy ingest
path" (an archived thread) and "Profile the wheel build" (Grok Build, which lists no `rename` where
its leader is off); `conflict` from "Wire the channel shim" while its terminal is busy — send a
message into it, and it waits on an approval until that is answered. A rename neither moves
`updated_at` nor emits a `meta` row. Every agent the mock lists carries `rename` except Grok Build
on the device whose leader is off. What a dictation hears is a script (`mock/speech.ts`), said once
however long the dictation takes: a socket that opens while another of the same person still listens
is the next segment of what goes on there, and hears silence. It knows two accounts (A24), `admin` /
`dev` and the member `alice` / `devdevdev`, with the registration switch closed and the account
routes of 3.9 behind the admin's role, so the sign-in form, registration, the Users screen and a
member's Settings can all be driven with no gateway. The scripted devices are the admin's: a
member's `hello`, device list and session list come back empty, a subscribe naming one of the
admin's sessions answers `not_found`, and a pushed frame reaches only the account that owns the
device it is about. Pairing walks `waiting → enrolled → online → agents` over about six seconds, and
the speech socket returns scripted partials — none on a socket opened with `partials=0` (A57) — and
a final transcript. The Mac runs the build `/api/config` reports, and the CI runner the one before
it, on an update the gateway tried and gave up on (`update_state: "failed"`, A36), so the list shows
a row with nothing to say beside a row offering Retry update; `device.update` is accepted, flips
that device to `updating`, and brings it back on the new build six seconds later, which is what its
`hello` would report (A22). Both halves of pairing by scanning are there (A23): `POST
/api/pairing/requests` mints a claim token for a host, `POST /api/pairing/requests/{token}/claim`
mints its pairing code and starts the same progress, and the host's status poll answers at once
instead of holding a connection for 25 s the way the gateway does — nothing in the app polls it.
Pairing codes, claim tokens and the install command are made as the gateway makes them
(`mock/pairing.ts`). Every agent carries the accounts of A33, and the two devices that are online
hold between them each shape an account can have: a Claude Code Max account with a tier and three
windows, a Codex `pro` account with 3 % left of its five-hour window, so that its ring is red and
all but empty and its meter is in the attention colour, a Grok Build account with the one window its
leader reads, the week (A53), pi's two providers — an Anthropic subscription and an *OpenAI API key
· api.relay.example* — and on the other device a Claude Code signed in nowhere, a Codex account
whose windows failed to read, and a Grok Build the machine's older client never looked at.
Antigravity's Google account, with the four windows `agy`'s usage query reports — five hours and a
week for each model group — is in the reply alone, since the device reads nothing of `agy`'s sign-in
for `hello`, which carries no account (A64, A68). For the others `withoutLimits` in
`mock/fixtures.ts` is what divides them: the device list and `hello` carry the accounts alone, and
only the reply to `device.agents` carries `limits`, `limits_error` and `limits_checked_at`, 900 ms
later, so the page's *Checking…* state is really seen. The mock and the tests share
`mock/fixtures.ts`, so a fixture change shows up in both.

Two gateway behaviours the mock used to be missing are in `mock/replay.ts`, so that a development
run can reveal the bugs they guard against. `session.send` is idempotent under its request id
(§8 rule 7, A12): the mock remembers what it answered per session and answers a repeat with the
same result without playing the message a second time, which is the whole reason Retry is safe.
And `session.subscribe` has a replay bound — 200 events here, where the gateway keeps 2 000 or
4 MiB, deliberately small so any session with history can reach it — answering `resync: true` with
no events for a cursor the buffer no longer covers, which is what drives the app's resync branch:
keep the transcript and ask the device for what follows the cursor. The mock's `session.history`
takes `after_seq` (A9) for that forward walk, as well as `before_seq`.

The session-flow amendments are in the mock too. `session.history` with `brief: true` cuts every
tool call the way A60 says (`mock/brief.ts`: input to 1 KiB, no output, no patch, each flagged),
and `session.block` still answers the whole block. Every agent on the Mac lists `close_terminal`
(A61), last, as the protocol's agent fixtures do, and the CI runner's client predates the
amendment. A Close on a row a terminal holds (`mock/closeTerminal.ts`) quits the agent after
1.2 s and closes the session as A39 does; "Typecheck the web app" answers `unsupported` (two Codex
terminals resume it by its id), "Refactor relay routing" answers `conflict` after 3 s (its `claude`
does not exit), and an agent without the capability answers `unsupported`.

The mock keeps task boards (A62, `mock/board.ts`) with no model behind them: `hello` and
`GET /api/config` say `board: {enabled: true, provider_name: "Example AI"}`, `PATCH /api/preferences` takes `task_board` as a
boolean, and `board.get` and `board.refresh` are answered by the mock itself, never by a device.
With the board off it answers `off` and keeps nothing. On, "Fix flaky auth test" has the demo
board: its first open answers `updating`, and the board arrives as `board.updated` 1.5 s later with
the protocol's example items and ids; every other conversation's board is empty. Refresh and Start
over answer `updating` and send the board again with a higher revision, Start over with new ids.
As on the gateway, every board's revision comes from one counter, which starts from the clock, so
a tab kept open across a restart of the mock never sees one go back. A socket watches a board it
asked for while subscribed to the session, until it unsubscribes, and turning the board off sends
every watching socket `board.updated` with no board and `off`.

The mock serves the MCP connector's web half (A71, `mock/connect.ts`) with no OAuth server behind
it. It knows two apps: **Example Assistant**, `client_id`
`https://assistant.example/oauth/client.json`, which shows as verified with the host
`assistant.example`, and **Example Helper**, `client_id` `scd_example_helper`, which shows as
unverified with the host `helper.example`. Besides their own `https` return addresses both accept
`http://localhost/api/mock-client/callback` and `http://127.0.0.1/api/mock-client/callback` on any
port (RFC 8252), and the mock answers that path itself with a plain page listing the parameters the
app would have received, so the whole flow runs offline. `GET /api/connect/request` answers 400 for
an unknown `client_id` or an unregistered `redirect_uri`, a `redirect` carrying `error`, `state` and
`iss` for a wrong `response_type`, a missing `code_challenge`, a method other than `S256`, a scope
other than `sidecode` or a foreign `resource`, and otherwise a ticket that lives 10 minutes, the
app and the account (its username). `POST /api/connect/decision` honours a ticket once and only for
its own account (400 otherwise), and Allow records the connection, replacing an earlier one for the
same app. `GET /api/connected-apps` starts `admin` with both apps, the assistant last used two
hours ago and the helper never, and an access token, "Research assistant", used yesterday; `alice`
starts with none. Rows carry `kind` (`oauth` or `token`) and `expires_at` (a token's, 90 days after
it was made; null otherwise), and a token's `host` is null. `POST /api/connected-apps/tokens
{"name"}` answers 201 with the token (`sco_pat_` and 256 random bits) this once, 400 for a name
outside 1 to 60 characters, and 409 "You can have at most 10 access tokens." for an eleventh live
one; nothing checks a token, since the mock has no `/mcp`. `DELETE /api/connected-apps/{id}`
answers 204 for the account's own and 404 otherwise, and deleting an account takes its
connections. The Settings routes refuse in the gateway's usual envelope
(`{"ok":false,"error":{"code","message"}}`), the connection page's in OAuth's
(`{"error","error_description"}`). With `RC_MOCK_MCP=off` every one of these paths answers 404 in
the usual envelope. To walk it, sign in and open (one line):

```text
http://localhost:5173/connect?response_type=code&client_id=https%3A%2F%2Fassistant.example%2Foauth%2Fclient.json&redirect_uri=http%3A%2F%2Flocalhost%3A5173%2Fapi%2Fmock-client%2Fcallback&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM&code_challenge_method=S256&state=demo&scope=sidecode
```

`client_id=scd_example_helper` shows the unverified app, and
`client_id=https%3A%2F%2Funknown.example%2Fclient.json` the request that is not valid.

## Structure

```
src/
  protocol/    wire types and frame shapes
  lib/         HTTP client, app socket and when it counts as lost (watchAway.ts), formatters, the words for a step (steps.ts) and for the files it is about (filesNamed.ts), which the transcript and the lists share, and what a form was refused (refusal.ts)
  stores/      zustand stores; timeline.ts is the pure event -> renderable-items reducer
  components/  the glass and what is made of it: discs, round buttons, rings, hint rows, chips, edge fades; dialogs, popovers, context menu, tooltip, segmented control, the fields of a form, and what stands where a list is awaited
  layout/      the top bar and the column of a page, the head of a page that is one card, the mark, and the landing rule
  features/    login, devices, sessions, chat, voice, live, consent, settings, connect, connected-apps, users, account-menu
               chat/ has folders of its own: header/, blocks/ (a row of the transcript), cards/ (what waits for an answer) and board/
  push/        Web Push subscription and service worker registration
  styles/      tokens.css and base.css
mock/          the mock gateway
tests/         vitest suites
```

Every user-visible string lives in `src/strings.ts`, the English table and the type; the Chinese
table beside it is `src/strings.zh-Hans.ts`.

The `session.subscribe` summary owns the current session state, turn, metadata and counters.
Buffered events rebuild the transcript and chat details without projecting an older state back
onto that summary. History also leaves the summary untouched; its first page restores chat
details only if no live event arrived while the request was pending. Live events continue to
update the summary. `last_seq` is an event cursor, not a revision of the summary: after a device
reconnect the gateway may have a fresh idle summary and an older running event in its buffer.

## Language

The app speaks English or 中文 (`Settings → Language`), and it starts in English whatever
`navigator.language` says — a developer whose system is Chinese still reads the agent in English,
and a surprise translation at first launch reads as a different product. The choice is
`language` in the settings store, persisted with the other preferences under the signed-in
account's key (`rc.settings.<username>`, A24), and `<html lang>` follows it.

`strings` is not a table but a view on one: a proxy that reads `stringTables[language]` on every
property access, so a component keeps writing `strings.compose.send` and needs to know nothing.
Two things follow from that. A change re-renders every open screen because `App` carries the
language as the key of its `<Routes>` — the socket and the session probe sit above it and are not
disturbed. And **no module may read a string at import time**: a table built at module scope
(`const TABS = [{ label: strings.nav.devices }]`) keeps the language the app booted in.
`src/layout/AppLayout.tsx` and `src/lib/errors.ts` build theirs inside a function for exactly that
reason.

`src/strings.zh-Hans.ts` is typed `StringTable`, so the compiler refuses it the moment a key is
added or renamed in English, and `tests/language.test.tsx` walks both tables to catch a missing
nested key that the type cannot see. The functions in the table (`archiveGroup(n)`,
`compose.ask(agent)`, `format.minutesAgo(n)`) are translated as functions, which is how
"3m ago" becomes "3 分钟前" while the number stays where it is.

Only the app's own words are translated. What the device reported — agent output, device names,
paths, branches, the name of a model — is drawn as it arrived. The exception is what a device words
itself and always in the same English: an approval's buttons, a permission mode, an effort, a speed.
`src/lib/optionLabel.ts` looks such a label up in `labels.option` of the string tables and draws one
that is not there as it came, so the composer reads "Sonnet 4.5 · High" in English and "Sonnet 4.5 ·
高" in Chinese, and what goes back to the device is still the id. `tests/optionLabel.test.ts` holds
every label `client/rc_client/agents` writes, so one without a Chinese word fails there. The product is
SideCode in English and 随码 in Chinese; "Claude Code", "Codex", "Grok Build" and "pi" stay in Latin
script, and each of the two interface languages is always named in its own script.

## The icon

`public/icon.svg` is the source: a near-black rounded square with three white dots at the corners of
a downward-pointing triangle, joined by grey bars that stop short of the dots. It matches the iOS
`AppIcon` and `src/layout/Mark.tsx`, the same drawing inlined for the top bar, the website and the
sign-in card. `icon-192.png`, `icon-512.png` and `icon-maskable-512.png` are rendered from it in a
headless Chrome; the maskable one is full bleed with the artwork inside the central 80 %. Change the
SVG and re-render all three together.

## Voice

Tapping the mic opens `WS /ws/stt` — the gateway's provider detects the language (A44, below) —
captures the microphone through an AudioWorklet with a ScriptProcessor fallback in 2048-frame
blocks (about 43 ms at 48 kHz, so the waveform hears a level in every 80 ms window), downsamples to
16 kHz mono PCM16LE, and sends roughly 120 ms binary frames. How the words reach the field depends
on what the gateway's speech backend can do (A57, `src/features/voice/dictationMode.ts`), decided
when the mic is tapped and kept for the whole dictation (`useVoice().start(mode)`):

- **Live**, when `hello` reports `stt.streaming: true` or, from an older gateway, no `streaming` at
  all: partial transcripts stream into the composer's own field, as they always have.
- **Batch**, when it reports `stt.streaming: false`: every socket is opened with `partials=0`,
  nothing is written into the field while listening (a partial that arrived anyway would be
  ignored), and the line over the field reads "Recording · transcribed when you tap Done" (录音中 ·
  点完成后转写) where live mode says "Transcribing live · edit before sending". Each segment's final
  transcript is held, and once the last one arrives the held texts and it, joined with a space as
  segments always are, are appended in one step to whatever the field holds then — words typed
  meanwhile stay first, as for a job that lands in the background — before polish runs as usual.

A page can silence nobody, so music keeps playing while a dictation listens. `recorder.ts` asks the browser instead for
`echoCancellation: 'all'`, which takes everything the computer itself plays out of the microphone's
sound (Chrome and Edge from version 141). A browser that knows only `true` and `false`, as Firefox
and Safari do, reads it as `true` and decides for itself how much it takes out.

While it listens, `VoiceMeter` stands where the words beside the field were, and two controls end
the row. **Done** is the round button with a check in it, disabled until the socket is listening. It
sends `stt.stop` and leaves the transcript in the field — nothing is ever sent by the act of
stopping the recording — and the click is answered in that same button at once: it holds a spinner
and takes no press while `stt.final` is on its way, the line over the field reads "Finishing the
transcript" until it lands, and the elapsed clock stops at the click. It is one element through
everything it does (`ComposerActions.tsx`), so the focus stays on it from Done to Send, and for a
moment after the words have come it sends nothing (`useSendGuard`, § "Behaviour worth knowing").
**Cancel** is a word in the microphone's place (`MicButton.tsx`), for as long as a dictation has the
field or the round button waits for its words (`canCancel`), in a conversation opened again
meanwhile as well. It ends the run and publishes nothing more (`useVoice().cancel()`), and a
microphone the browser hands over only after the press is closed at once, with nothing sent or
reported (`recorder.ts`); what a live run has already written is taken out of the field again unless
something else has written there since, and a batch run had written nothing. A run the job store has
is closed there (`abandon`): what it still says lands nowhere, and what was typed stays. The
microphone and Cancel turn up under the same finger, so a press that follows one of the two within
700 ms and means the other is not taken (`usePlaceGuard`). There is no time limit; a long dictation
is cut into segments whose transcripts are joined in order. Reaching for the field takes it back and
stops listening: a keystroke does it, and so does a pointer down on the field itself, which is how a
person stops the dictation to read what was said. A live dictation ends there with the words
recognised so far already in the field. A batch one has written nothing yet, so reaching for the
field — listening, or after Done while the words are on their way — hands it to the job store
instead, exactly as leaving the session does (`useVoice().takeover()`): the open segment is stopped
and its final awaited, and the composer is free at once. The round button holds the spinner, with
"Finishing the transcript" over the field, only until the person types; then Send is theirs again
while that line keeps saying the words are coming, and the transcript is appended after whatever was
typed when it lands, then polished under the job store's rules. Where the terminal takes the session
mid-dictation the run ends as it does for a hand on the field: a live one with the words it has, a
batch one in the job store. A computer that goes offline ends none: the words come from the gateway
and go into the draft, so the dictation is spoken to its end, with Done and Cancel where they were,
and a press on the field, which is disabled then, takes nothing back. Only Send waits for the
computer, and a new dictation: one whose permission is given after the computer went offline does
not begin (`mayBegin` in `useComposerVoice.ts`). The field's own programmatic focus — taking a
command row, say — is not a pointer and ends nothing. The mic is hidden entirely when the gateway
reports `stt.enabled: false`. Before any of this a press asks for the dictation permission, and
while a voice assistant call holds the microphone it says so instead (§ "The AI features'
permissions (A65, A66)").

A batch dictation's words exist only in each segment's final, so losing a segment never goes
unsaid. A failure of a segment, a socket that closes without its final, or a cut whose new socket
cannot connect costs that segment alone, and the others are awaited, never cancelled. The newest
segment's loss stops listening as Done would; the run then ends with what the others held, at
once when none is still out. An older segment, one already told to stop, that is lost is only
noted: listening goes on, and the run ends with the notice at Done. The first loss's notice
stands. A final that never comes within 30 s ends the run the same way. A cut still connecting
when Done is tapped had no audio yet, so its socket is closed, failed or not, and the run ends as
soon as the others have spoken. The held text lands first, then the notice: the gateway's message,
or "Transcription failed.". The notice has one source wherever the run is: the controller's error
for the run the composer follows, and, for a run handed to the job store, the job, which ends
`interrupted` carrying it (`DictationJob.notice`), so whichever composer opens the session shows
the same line over its field. Typing does not clear it — `drop`, which every edit calls, keeps a job that
carries a notice — and it goes when it is dismissed, the draft is sent, or a new dictation begins
(`forget`). A live dictation's failures read as before.

Words that land never interrupt an input method. While the field is composing, between
`compositionstart` and `compositionend`, a batch dictation's words — in the open composer or from
the job store — wait, and land once the composition ends, committed or cancelled, in the next task
so the input that ends it is in the field first (`useImeGuard().whenComposed`, which the composer
also hands the store as its field's gate through `open(key, gate)`); polish follows as usual.
Words still waiting when the composer goes land as it goes, in a microtask after the rest of the
composer has let go of the session, so a job that ends then is unseen and its session's row says
so. After a sign-out none land at all: the composer's own landing checks the job store's epoch
(`jobsEpoch`), as the store's sinks do.

Words also land in the draft they were dictated for. Every dictation remembers the queued message
the field was editing when the mic was pressed (`editTs`, null outside an edit). If the field is
editing a different one when the words arrive, or that edit is on its way back into the line, they
go to the draft set aside (`landsAside`, `useDrafts().setAside`), unpolished, and come back with
it. A dictation begun inside an edit lands in that edit while it is open, and in the draft it gave
back to once it has ended.

**The listening row** (A57, both modes) is a scrolling waveform and the elapsed timer right after it
— `m:ss` in whole seconds, monospaced so it never jitters and as wide as `59:59` from the start, so
nothing moves at ten minutes, stopping at 59:59. The two are 240 px wide beside the field; where the
field is on a row of its own they have the whole row under it, and a batch dictation into an empty
field, which has no words to show, has the field's room as well and no placeholder. The waveform
(`Waveform.tsx`) is a canvas hidden from assistive technology:

- `LevelSampler` (`waveformSampler.ts`, pure) closes an 80 ms window on a fixed grid. A bar's
  level is the RMS of all the audio its window held: the recorder reports each worklet block's
  energy — the sum of its squared samples — and length beside its peak, which a cut still waits
  on, and the window takes `√(Σ energy / Σ samples)`, mapped as
  `clamp((20·log10(rms) + 50) / 40, 0, 1)` — −50 dBFS is a dot, −10 dBFS full height. A block's
  peak would sit at the top under Chrome's gain control and draw a fence of full bars. A release
  lets a falling level keep 55 % of the bar before it. The row starts full of resting dots, as if
  silence had been recorded, so it never shows an empty stretch. A tick that fires late takes the
  slot that is due and a catch-up tick adds nothing, so the bars never run ahead of the clock;
  slots a throttled background tab skipped are filled with the bar before them decaying to dots,
  so no bar repeats the one before it. The levels reach it through `LevelFeed`, outside React
  state: the composer renders once a second for the timer, never for a level.
- `paintBars` (`waveformFrame.ts`, pure) places 3 px bars with fully rounded ends on a 6 px pitch,
  gliding left at 75 px/s with sub-pixel offsets; a new bar is born inside the 6 px trailing fade
  and grows from a 3 px dot over 120 ms, eased out, to a height of `min + (max − min)·level^1.5`,
  so ordinary speech spreads over the range and only loud syllables reach the top; bars stay
  within 60 % of the 30 px row, centred, and fade out over the leading 24 px. Silence is a gliding
  row of dots.
- `WaveformCanvas` (`waveformCanvas.ts`) draws one `requestAnimationFrame` at a time at the device's
  pixel ratio, in the canvas's own CSS colour (`.voice-bars`' `--text-object`, read back every half
  second, so a theme reaches the bars). It starts only once a `ResizeObserver` reports a size, stops
  while the page is hidden and for good when the row unmounts.

The waveform and the timer fade in from 0.98 scale over 180 ms, appearing with the line over the
field in one render. At Done the glide decelerates to a stop over 200 ms and no bar arrives, and the
timer cross-fades in 150 ms to "Transcribing…" (转写中…, the session row's `rowTranscribing`), which
ends where the timer ends and covers the waveform's tail, so nothing in the row moves; where larger
text leaves the waveform less room than the word needs, the word is cut short. The bars
under the label and its clearance are gone within 80 ms, ahead of the label; against that edge every
bar is whole or not drawn at all, judged where it stands as the cover closes, so none slides back
out while the glide slows and no faint sliver is left there. The bars that remain dim to 0.35 while
a highlight, `0.35 + 0.65·exp(−((x − sweepX) / 36)²)`, travels over them, from 36 px before the
first to 36 px past the last — the label's leading edge less its clearance — at a constant speed,
and starts over at once, one pass taking `max(1.4 s, (barsEnd + 72) / 480)`, so it lights bars for
nearly all of every pass. The round button is one size whatever it holds, so the spinner sits where
Send will be and the waveform never changes size. Once the words are in, the ordinary row is back in
the same render as the listening row goes and the line over the field changes, so the composer moves
once. Under Reduce Motion (`useReducedMotion`, read by the waveform) the bars step one slot per
window with no glide and no growth, rest dimmed without a sweep, and the timer gives way to the
label without a fade. The styles are `src/features/voice/voice.css`.

**While dictation runs, the field follows the words** (`docs/DESIGN.md` § "The composer"). The field
grows with its content to eight lines and scrolls inside after that (§ "Behaviour worth
knowing", **The field fits what it shows**), and a dictated write brings no caret with it, so a long
transcript used to sit on its first screen until Done. Each transcript write — every partial, and
the final one that lands as the run ends — sets `followTail` in `Composer.tsx`, and the effect that
measures the field (`fieldFit.ts`) reads the flag once and puts the last line in view by setting
`scrollTop`, never animating it. Typing sets nothing, because a caret keeps itself visible, and
neither does a polished answer or an Undo: those are the person's draft again. A batch dictation
(A57) writes once, at its end, and that write follows its tail the same way; while it listens there
is nothing to follow.

## Background dictation

A dictation that has had Done tapped belongs to `useDictationJobs` (`src/stores/dictationJobs.ts`),
not to the composer, which `ChatPage` remounts per session (`key={key}`). The ruling is
`docs/DESIGN.md` § "The composer", **Dictation keeps going when you leave**; this is the web side:

- `useVoice` takes an `onDetach` option. When the composer unmounts while the controller is
  listening or finishing, it asks `onDetach` for a sink, tells a listening run Done (implicit Done)
  and keeps its sockets, timers and segments alive; the sink replaces `onTranscript`. With no sink
  the run is torn down as before. `onTranscript` and the sink also get `interrupted`, true for a
  failed socket or a gateway that never answered within 30 s.
- `useComposerVoice` hands over `handoff(key, { base, applied, plan })`: the partial words leave the
  draft if it still equals `applied`, the job is `finishing`, and the final transcript is appended
  to the stored draft with `mergeDraft` before polish starts (`useDrafts.setText`, the store the
  draft already lives in). The model plan (model, strength, context) is frozen at that moment.
- Polish runs through the store for every dictation, in the open composer too. The store reads the
  draft when the answer arrives, never a component's ref, and applies it with `applyPolished`, so an
  answer that finds the draft changed is dropped and a late one can never overwrite newer typing.
  The request carries an `AbortController`: `drop` (an edit, a send, a new dictation) and sign-out
  abort it. This fixes the stale-closure bug where an unmounted composer's `textRef` was compared.
- The composer reads its job: "Finishing the transcript" / "Polishing…" over the field and the
  spinner in the round button while one runs, and the Polished · Undo or failure note once it is
  ready. A new dictation is not offered while a job of that session is finishing, since a session
  has one job: Cancel has the microphone's place while the button waits, and where the person has
  typed over the wait the mic is back but disabled until the words have landed. Starting one drops a
  polish still out.
- Each dictation is a run of its own inside `useVoice`, with its own sockets, segments and timer;
  the composer follows one run, and a run it hands on keeps going and reports to its sink. That is
  how the job store can take a run over while the composer stays on screen.
- A57: a batch dictation is handed over at a switch, and also when its field is reached for or the
  terminal takes the session. It has written nothing into the draft, so `applied` equals `base` and
  there are no live words to take out; the sink gets the held segment texts and the last final
  joined, in one write, through the open field's gate, and to the draft set aside when the field is
  editing a queued message the dictation did not start in. `Handoff.mode` becomes the job's `mode`:
  typing while a batch job is finishing (`drop`, called by every edit) never drops it but sets
  `typedOver`, which gives Send's slot back, and the transcript is appended after the typed words. A
  live job keeps the slot as before. A final that never comes, or a failed socket, ends the job
  interrupted with the held segment texts kept, or with nothing written when none were held, and
  with the notice the composer shows.
- `DictationRowLabel` draws the trailing label of a session's row, `SessionLine`, in either list
  (`voice.rowTranscribing`, `rowPolishing`, `rowReady`, `rowInterrupted`; English and zh-Hans).
  Opening the session clears a finished job's label.
- Jobs are keyed by session key alone, not by account: the store is emptied on sign-out
  (`signOut`), which aborts polish runs, closes the sockets of handed-over runs and makes any sink
  handed out before it inert, so a late transcript writes into no one's draft.
- The store holds no audio, never retries a transcription and has no send path. The gateway's
  per-account speech stream cap is 8, usually enough for the overlap; switching quickly across more
  than four long dictations can still hit it. Tests: `tests/dictation-jobs.test.tsx`.

## Dictation polish (A29)

A finished dictation can go through the model the gateway operator configured before the person
reads it, on the person's own switch. The gateway says whether it can (`hello.polish.enabled`,
kept in the connection store, `{enabled: false}` by default and on an older gateway), and the
Settings page's Voice group offers three things only when it can: the switch "Polish dictation
with AI", a model menu filled from `GET /api/polish/models` when the rows render with the switch on
(the first model is chosen when none was; a failed fetch keeps the menu and puts "The model list
could not be loaded." in the Model row's own line), and a Moderate / Strong control. The switch's
row says what leaves the browser and when: what was dictated and the last few messages, sent
through the gateway to the model provider it names (A65) only while the switch is on. The switch
reads on only while this browser also holds the polish permission, which turning it on asks for
(§ "The AI features' permissions (A65, A66)"). A gateway without the feature shows the switch
disabled with "This gateway has no polish model configured" as that row's sentence. The three
values live in the settings store per account
(`polishEnabled`, `polishModel`, `polishStrength`).

In the composer the words the recogniser produced land the instant dictation ends, exactly as
before; the line over the field then reads "Polishing…" while `POST /api/polish` is out with the
dictated span alone — the `dictation` bookkeeping already knows where it starts — the model, the
strength, `language: "auto"` (the gateway transcribed the words and detected their language, A44)
and the open session's last twenty `user_message` / `assistant_text` blocks, oldest first, each
trimmed to 4000 characters (`src/features/voice/polish.ts`, pure). The answer replaces only that
span, never a character the person typed, and "Polished · Undo" stands over the field until the next
edit or send; Undo puts the dictated words back. A failure leaves the words and shows "Polishing
failed, your words are unchanged" there for a few seconds. While the request is out the spinner Done
became stays in the round button: there is no Send, Enter does nothing — it is Send, so it waits
with it — and the "…" beside the button, drawn while a turn can be stopped, offers Stop alone. The
button becomes Send the moment the field holds what will be sent: the polished words when the answer
lands, the dictated ones when the request fails, and the person's own the instant they type over the
wait, which drops the request. The first two came by themselves, so Send takes no press for 700 ms
after them (`useSendGuard`). Which of the three it holds is one pure function of the dictation state
and the polish phase (`src/features/voice/primarySlot.ts`). Nothing is ever sent by itself: polished
text is a draft like any other.

**The mock** reports `polish.enabled: true` with `provider_name: "Example AI"` (A65), serves two models, and polishes with a 600 ms delay by
dropping "um"/"uh", merging doubled words, capitalising and closing the sentence, so the whole flow
can be watched; its speech-to-text final transcript carries fillers on purpose. Tests cover the pure
helpers, the slot over every pair of phases, the composer flow (success, failure, the slot and the
Enter key while the request is out, a typed edit that drops it, undo, both disabled cases), the
settings group in both gateway states, the per-account keys and the three protocol fixtures.

## The voice assistant

`src/features/live/` is the panel of the experimental voice assistant (`docs/LIVE_ASSISTANT.md`,
§ "The web panel" has the detail). Its entry is a button in the top bar and in the terminal's
header, and in a conversation an item of the header's "…" and, while a call is on, a button in the
capsule (`chat/header/CallCell.tsx`). A page that draws none of these — a new session, the website,
the password reset, `/connect`, a conversation that is gone — shows a call that is on in its top
right corner (`CallCorner.tsx`), with the same panel, and no trace of the assistant without one.
`App` draws it beside its routes, and a page with an entry says so (`usePageEntry.ts`), so a page
added later has it too. No entry is drawn unless `GET /api/live/status` says the assistant is
enabled for the account. Start is offered only when the status also says a call can start, and an
account that cannot have one is told why in place of Start. The panel is a sheet of the menus' glass
on the body (`LivePanel.tsx`), 8 px under the bar, the capsule or the disc it belongs to. The call
(the microphone, the audio context and `WS /ws/live`) is page-level state in `liveCall.ts` and a
store, not a screen's, so a change of route leaves it alone, and it ends when the person hangs up,
the gateway ends it, its permission is withdrawn, the account changes or signs out, or the page is
closed. Each call's conversation is kept in this browser's `localStorage` under the signed-in
account, the newest 20, and never goes to the gateway. The player (`player.ts`) is the only jitter
buffer in the path, since the Live API's audio arrives at real time. Tests are in `tests/live/`;
they run the panel against a fake socket and fake audio.

Start talking asks the gateway for the status again and, without this browser's permission for the
service it names now, asks for it before anything is dialled; Settings › Voice ends with the Voice
assistant switch, which withdraws it, and a call that is on in any tab of the browser ends with it
(A65, § "The AI features' permissions (A65, A66)").

## The task board (A62)

The gateway keeps, for each conversation an app of the account has opened, a short list of what
the person asked for and where each request stands, made by the operator's language model from the
conversation's recent rounds (`protocol/PROTOCOL.md`, A62). The web shows it and asks for it; it
makes nothing itself.

- **Whether it is offered.** `hello.board` lands in the connection store as `board`: null before a
  `hello` and on a gateway older than A62, which offers no board anywhere; `{enabled: false}` takes
  the board out of the header, and the Settings switch cannot be turned on there and says "This
  gateway has no task board model configured" (此网关未配置任务看板模型), though a board that is on can still be
  turned off. `GET /api/config` carries the same object.
- **The copy.** `src/stores/board.ts` keeps each conversation's board and its status by session key,
  in memory only. `board.get` is sent only once the conversation's `session.subscribe` has answered,
  never beside it — on opening it and after a reconnect subscribed it again, because the gateway
  lets a socket watch a board only while it is subscribed — and when the page comes back to the
  front with it open (`features/chat/board/useBoardRequests.ts`, with `useFrontConversation`
  answering whether the page is in front); `board.refresh` is sent when the account's `task_board`
  turns on, here or in another app, so the open conversation is followed at once. One `board.get`
  per conversation is out at a time. The gateway numbers every write of any board from one counter,
  so a conversation's `revision` only grows, by steps of any size, even across a board deleted and
  made again. A reply or a `board.updated` whose board has a lower `revision` than the one held is
  dropped whole, its status included; one with no board clears the copy and its status is taken,
  since the gateway then holds none; `board.refresh` answers a status alone, which is taken. A state
  the build does not know reads as `stale`, and a reason it does not know as its state's generic
  line. An `unsupported` refusal takes the board out of the header. A preference that is off, or
  absent, turns every copy `off`, because the gateway has deleted every board of the account;
  sign-out empties the store, and so does a tab that becomes another person's (§ "Accounts").
- **Its cell** is in the capsule at the end of the conversation's header
  (`header/ChatControls.tsx`), after the to-dos, in both timeline details: "Board" (看板) with the
  count of doing and to-do items in a small pill, and the word alone while the board is off,
  unavailable or has nothing open. In a window of 640 px or narrower it is an item of "…" with the
  count at its end, beside To-dos, so that the title has their room.
- **The panel** (`BoardPanel.tsx`) hangs 8 px under the capsule, aligned to its end
  (`header/HeaderPanel.tsx`), 352 px wide and at most 60 % of the window tall with the items
  scrolling, and nearly the window's width and 70 % on a phone. It is headed "Task board" (任务看板)
  and, while the gateway keeps the board (current, updating or stale), offers Refresh (刷新) and a
  menu with Start over (重新整理) and Turn off in Settings (在设置中关闭), which leads to `/settings/general`.
  The menu opens inside the panel, so that a press on it is a press in the panel; Start over asks
  first, in the panel, "Rebuild the board from the latest rounds? Its current tasks are replaced."
  (根据最近几轮重新整理看板？当前任务会被替换。) with Cancel focused, and only then sends `board.refresh` with `rebuild:
  true`. The items stand under Doing (进行中), To do (待做) and Done recently (最近完成), in the gateway's
  order, a group with nothing in it not drawn, each one line of plain text that wraps behind a quiet
  glyph (`header/ItemGlyph.tsx`, which the to-dos share): a filled dot for doing, a hollow circle
  for to do, a check for done, done items in the secondary ink. Item text is never Markdown, a link
  or markup.
- **The note** under the board follows the status:

| Status | Drawn as | 中文 |
| --- | --- | --- |
| `off` | "See what you asked for in this conversation, what is being done and what is left." and **Enable** | 查看你在这个对话里提出的要求、正在做的和还剩下的。· 启用 |
| `current`, no board or no items | "No tasks yet. What you ask for in this conversation will show up here." | 还没有任务。你在这个对话里提出的要求会出现在这里。 |
| `current` | The board, "Updated 4m ago" (the relative time on the gateway's clock) | 4 分钟前更新 |
| `updating` | The board as it is with a small spinner and "Updating…"; a first board three still lines | 更新中… |
| `stale` / `device_offline` | The board, "Can't update while the device is offline." | 设备离线，暂时无法更新。 |
| `stale` / `model_failed`, `invalid_output`, `history_unavailable` | The board, "Couldn't update just now." and **Retry**, a `board.refresh` | 暂时无法更新。· 重试 |
| `stale` / `rate_limited` | The board, "Updates are paused for a while." | 更新已暂停，稍后会继续。 |
| `unavailable` / `quota_exceeded` | The board if any, "The task board is paused on this account for now. You can still control your agents and type messages." | 此账户的任务看板暂时不可用，控制 Agent 与手动输入不受影响。 |
| `unavailable` / `subscription_required`, `billing_not_configured` | The board if any, "The task board isn't available right now. Try again in a moment." | 任务看板暂时不可用，请稍后再试。 |
| `unavailable` / `unsupported` | No cell in the header | – |

  A board built without the conversation's older rounds (`partial`) adds "Built from the latest
  rounds of this conversation." (根据本对话最近几轮整理。). Before the gateway has answered the
  panel shows the three still lines alone.
- **Turning it on.** Enable in the panel closes it and opens the disclosure
  (`BoardConsent.tsx`), the same one the Settings row opens: "Turn on the task board?" (开启任务看板？),
  what it is for, then four points — what is sent and to which model provider, named where the
  gateway names one (A65), what is kept, what to be careful of, and that the permission is the
  account's on every device — and **Not now** (暂不) beside **Agree and continue** (同意并继续).
  Only Agree writes, with
  `PATCH /api/preferences` `{task_board: true}`; the account holds it once the gateway's reply says
  so, never ahead of it, so the `board.refresh` that follows finds the board on. A refusal stays in
  the dialog.
- **Settings › General › Reading** ends with the **Suggested replies** row (`settings/SuggestionsRow.tsx`,
  A83), and before it stands the **Task board** row (`settings/TaskBoardRow.tsx`): a
  switch that shows the account's stored value, with the note that says what turning it on sends,
  to the model provider the gateway names where it names one (A65), and that turning it off deletes
  every board. Turning it off is always possible while it is on,
  whatever the gateway says, and writes `{task_board: false}` at once, so the promise that turning
  it off deletes every board can always be kept. Turning it on brings the disclosure first, and
  only where the account can use the board: on a gateway that keeps none the off switch is disabled
  with its note. The switch moves when the gateway answers, and a refusal is said in place of the
  note.
  `task_board` is not one of the A41 fields (`stores/preferenceFields.ts`): this browser never
  writes it up from a value of its own, after a `hello` or at any other time, and never writes
  `true` where the board cannot be had.

Tests: `tests/board-store.test.ts` (the frames, the revision rule, off, sign-out and another
account, and when a conversation asks), `tests/board-panel.test.tsx` (its cell, the groups, plain
text, every state, Refresh, Start over, Turn off in Settings, Enable and the disclosure),
`tests/board-settings.test.tsx` (the row, the disclosure before the write, off at once and on a
gateway that keeps no boards, never written up), `tests/board-fixtures.test.ts` (the protocol's
examples) and `tests/mock-board.test.ts`.

## The AI features' permissions (A65, A66)

Four features send what the person says or wrote through the gateway to a third-party AI service:
dictation, AI polish, the voice assistant and the task board (`protocol/PROTOCOL.md` § 8 rule 23).
Each asks first, on a screen of its own in the words of § 8.1, and nothing is sent for it, and no
microphone is asked for it, until the person agrees.

- **The screen** is `features/consent/ConsentDialog.tsx`, which every permission uses: the title,
  what the feature is for, its points as a list, the paragraphs after them, then **Not now** (暂不),
  which has the focus, beside **Agree and continue** (同意并继续). Agreeing runs what the caller
  keeps and closes; a refusal of it stays in the open dialog. Not now, Escape, the close button and
  a press outside are a decline.
- **The names.** The words name the service the gateway names: `stt.provider_name`,
  `polish.provider_name` and `board.provider_name` from the last `hello`, and from
  `GET /api/config` before the first one (`features/consent/providerNames.ts`), and the voice
  assistant's `provider_name` from `GET /api/live/status`. A name is read as data
  (`lib/providerName.ts`): trimmed, and none when it is empty, longer than 40 characters or holds a
  control character. With none the screen draws the unnamed words.
- **Where they are kept.** Dictation, polish and the assistant are this browser's permissions, per
  account and feature, in its storage under `rc.consent.<feature>.<account>` — each gateway origin
  has storage of its own — as `<text version>|<provider name>`: version 1 for dictation and polish,
  2 for the assistant, the name empty where the gateway names none (`stores/aiConsent.ts`, over
  `stores/browserStorage.ts`). One
  whose version or name differs from the current ones is none, and the screen comes back. Each is
  withdrawn by its switch in Settings › Voice. All three, and the polish refusal below, are removed
  when the account signs out here, and kept when the gateway ends the session. Other tabs follow
  through the `storage` event. Nothing of it is uploaded.
- **Dictation** asks at the first press of the microphone, before `getUserMedia` and `WS /ws/stt`:
  "Turn on dictation?" (开启听写？). Agree and continue starts that dictation; Not now records
  nothing, and the next press asks again. Settings › Voice opens on **Dictation** (听写,
  `settings/DictationRow.tsx`), a switch that reads the permission — on asks, off withdraws — over
  the sentence that names the service. Where the gateway transcribes nothing and no permission is
  held it is drawn disabled with "This gateway has no transcription service configured."; a
  permission held there can still be withdrawn.
- **Polish.** "Polish dictation with AI" reads on exactly while the account's `polish_enabled` is
  true and this browser holds the polish permission. On asks "Turn on AI polish?" (开启 AI 润色？)
  and then writes `polish_enabled: true`; off withdraws the permission and writes `false`. When the
  account's polish is on and this browser never agreed — another device turned it on, or the
  version or the name changed — the first dictation to be polished asks once its words are in the
  field and before `POST /api/polish`: Agree polishes it; Not now keeps the words as dictated and
  keeps a refusal (`rc.consent.declined.polish.<account>`, the same `<version>|<name>`), so
  dictation does not ask again until the switch is turned on here or the version or the name
  changes. A dictation handed to the background (§ "Background dictation") is polished only with
  the permission held; without it its words land as dictated and nothing asks.
- **The voice assistant.** Start talking (开始对话) asks the gateway for the status again, since the
  service it names may have changed since the panel opened, then starts the call for a permission
  that matches, asks "Talk to your sessions. A call shares the following:" (和你的会话聊聊。一次通话会共享以下内容：)
  for the service named now, or does nothing when the assistant is no longer available, the page is
  closing or the account changed meanwhile (`features/live/startCheck.ts`). Closing the panel before
  the answer comes cancels the start, so no call opens after it is closed (`useStartTalking.ts`).
  Agree and continue starts the call; Not now starts nothing. The screen is drawn inside the panel
  (`LiveConsent.tsx`). Settings › Voice ends with **Voice assistant** (语音助手, `LiveSettingRow.tsx`),
  drawn wherever the gateway offers the assistant or the permission is held: a switch that reads the
  permission, asks when turned on and, turned off, withdraws it. The call watches the permission
  itself (`withdrawCall` in `liveCall.ts`), so one that is open, or still starting, ends in
  whichever tab it is.
- **The task board's** permission is the account's `task_board`, as § "The task board (A62)" says:
  its disclosure and its Settings note name the model provider, and the disclosure's fourth point
  says the permission is the account's on every device, kept at sign-out and withdrawn by turning
  the board off.
- **A microphone the call holds** (A66). A press of the microphone while a voice assistant call is
  connecting or live records nothing and says "The voice assistant call is using the microphone.
  Hang up to dictate." (语音助手通话正在使用麦克风。挂断后才能语音输入。) over the field, with **Hang up** (挂断), which ends
  the call, and **Close** (`chat/MicHeldNotice.tsx`). It stays until one of them is used or the next
  dictation begins.
- **Add device** says under its first paragraph where messages go: to the computer, whose coding
  agent sends them to its own AI provider under the person's account there, while SideCode sends
  them to an AI service only for the features turned on, each asking first.

The words are the protocol's in both languages; A8 says "click Send", as on the Mac and Windows. The
mock names `Example AI` for dictation, polish and the board, so `npm run dev:mock` shows the named
words; it serves no voice assistant.

Tests: `tests/ai-consent.test.ts` (keys, versions, names, the polish refusal and sign-out),
`tests/consent-dialog.test.tsx`, `tests/voice-consent-composer.test.tsx` (the microphone, the notice
and the first polish), `tests/live/consent.test.tsx` (Start and the Settings switch), the Voice cases
of `tests/SettingsPage.test.tsx`, the named board in `tests/board-settings.test.tsx`, the Add device
line in `tests/AddDeviceModal.test.tsx` and the status's name in `tests/live/api.test.ts`. The suites about what dictation and polish do once
allowed start from an account that agreed to both (`tests/voiceConsent.ts`).

## Connecting an app through MCP (A71)

An app such as an AI assistant connects to the account through the gateway's MCP connector, whose
OAuth authorization endpoint is this app's `/connect` (`protocol/PROTOCOL.md`, the connector). The
web owns two screens of it and says them in the words the contract freezes (M1–M34, M23 unused,
`connect` and `connectedApps` in the string tables); the other apps have neither.

- **`/connect`** (`features/connect/`) is a route of its own outside the app's shell. The navigation that arrives from the app's site carries no session cookie
  (SameSite=Strict), but the page's own requests do, so whether anyone is signed in is the answer to
  `GET /api/connect/request` with the query exactly as it arrived: a 401 signs the tab out, and the
  app takes the browser to the login card with `from`, which returns to `/connect` with the same
  query after a sign-in or a registration. While the request is
  read the page shows the app's spinner. A 400, or the 404 of a gateway whose connector is off, is
  M13 alone on the card, and a request that could not be read for another reason is the app's
  generic sentence with **Retry**. A `redirect` (a refusal the gateway sends back to the app) is
  followed at once with `window.location.assign`. A request is the card: the mark, M1 as the
  heading, M2, M3 only for an unverified app and in the attention tint, M4 over M5–M8 as a list, M9,
  M10, then Cancel (M12) and Allow (M11, primary), and M24, which signs out and comes back through
  the login card. Nothing is focused for the person. Allow and Cancel post
  `POST /api/connect/decision` and follow the `redirect` it answers; both hold while it is out, a
  400 or 404 (a ticket the gateway no longer honours) is M13, a 401 signs out, and any other failure
  says the app's generic sentence over the buttons and gives them back. Only an `http` or `https`
  address is ever followed (`leaveTo.ts`); any other is M13. The card is the sign-in page's
  (`.page-card`, § "Layout and styling"). It breaks a long name, host or account anywhere, and its
  two buttons share a line only while both fit and grow with large text.
- **Settings › Connected apps** (`features/connected-apps/`, `stores/connectedApps.ts`) is a
  section between Voice and Account, shown once `GET /api/connected-apps` has answered; a 404 hides
  it, and its address then leads to `/settings`, while until the answer it waits rather than
  leading away. Its title is M14, its sentence (and the narrow list's) M15, on the canvas over the
  card. Each app is a row: its name with an Unverified badge (M20) for an unverified one, then its
  host, M17 and M18 or M19 as facts on one line, which wraps with no line starting or ending on a
  dot (`.facts`, `components/ui.css`), the dates long and in the interface language, and Disconnect
  (M21), which asks with M22 in a confirm whose title and button are M21; the row goes once the
  gateway answers 204, or 404 for an app it no longer knew. No app is M16. Any other failure is the
  app's generic sentence with Retry. The list is read each time Settings opens and forgotten at
  sign-out.
- **Access tokens**, for an assistant that asks for a key instead of a sign-in page.
  An access token's row (`kind: "token"`) has the Access token badge (M30) instead of Unverified
  and no host, and says M17, M18 or M19, then when it expires (M31). Under the list, on a card of
  its own, **Create access token** (M25, with M26 as its sentence) opens a dialog
  (`CreateTokenDialog.tsx`): M25 as its title, M26, the name (M27, 1–60 characters, focused), M4
  over M5–M8 (`connect/Abilities.tsx`, the connection page's own list), M9 naming the typed name
  (an ellipsis while it is empty), M10, then Cancel (M12) and Create (M28), which waits for a name.
  `POST /api/connected-apps/tokens` answers with the token this once: the dialog then says M29 and
  shows the token and the server URL (M32, the gateway's `public_origin`, or this page's origin
  where it reports none, with `/mcp`), each whole on the grey a command stands on, with its own Copy
  (M33, which reads Copied for a moment; the token's is focused) beside it or, where the line has no
  room, under it, and Done (M34). The list is read again at once. A 409 (ten live tokens) is said in
  the gateway's own sentence, anything else in the app's generic one, and the form stays as it was.
  Copy and Done are `common`'s words, which read the same as M33 and M34.

Tests: `tests/connect-page.test.tsx` (spinner, verified and unverified, M13, Allow, Cancel, a
refusal sent back, only http and https, signed out and back with the same query, a 401 from the
request, Use another account, 中文, the large-text rules), `tests/connected-apps.test.tsx` (hidden
on 404, place in the nav, rows and dates in both languages, empty, failure and Retry, Disconnect and
its confirm, sign-out, token rows, Create access token and its one-time view, Copy, the server URL,
the limit of ten), `tests/connect-words.test.ts` (every M word in both languages) and
`tests/mock-connect.test.ts`. Every other suite opens Settings on a gateway without the connector:
`tests/setup.ts` mocks `fetchConnectedApps`, which `connected-apps.test.tsx` unmocks.

## No dictation language on the web (A44)

The ruling is `docs/DESIGN.md` § "The control row" and the Voice row of § "The Settings screen";
this is what it changed here. The web only ever transcribes on the gateway, and the gateway's
provider detects the language of every transcription, so there is nothing to choose:

- The words beside the composer's field are, from the leading edge, Up next (only while something is
  queued), the permission mode, and the model with its effort (`SessionWords.tsx`,
  `OptionPickers.tsx`). There is no language among them, and none is handed down from `ChatPage`.
  The web keeps the words; the phone draws the same row as icons.
- `SttSocket` opens `WS /ws/stt` with no language, and `useVoice` takes none; the one query a socket
  can carry is a batch dictation's `partials=0` (A57). The polish
  request always says `language: "auto"`.
- Settings → Voice offers no language. Its first row, **Dictation** (A65), is the permission to
  send the audio to the gateway and nothing else, and reads "This gateway has no transcription
  service configured." while `stt.enabled` is false and no permission is held.
- The settings store has no dictation language: `sttLanguage`, `setSttLanguage` and the
  `stt_language` entry of the synced keys (`src/stores/preferenceFields.ts`) are gone, so the web
  never reads `stt_language` from `hello` or `preferences.updated` and never writes it up, not even
  once for an account that has not set it. It is the language an iPhone's own recogniser listens
  for, and the iPhone owns it; `Preferences.stt_language` stays in the wire types. The connection
  store keeps `stt.enabled`, and since A57 `stt.streaming`, but not `stt.languages`, which is always
  `["auto"]`. `/api/config` carries the same `stt` and is typed to match; the composer reads `hello`,
  which is also where `stt.enabled` comes from.
- The mock reports `stt.languages: ["auto"]`, A57's `stt.streaming` — true, or false with
  `RC_MOCK_STT=batch` — and A65's `stt.provider_name: "Example AI"` in `/api/config` and `hello`,
  and its `/ws/stt` reads no `language`, so one
  an older app sends is ignored as the gateway ignores it; it reads `partials=0` and then sends no
  partials. It still keeps
  an `stt_language` a `PATCH` carries, as the gateway does.

A browser that stored a dictation language before A44 keeps the old key in its settings entry in
`localStorage`; nothing reads it.

## Messages from other agents (A30, A34)

A `user_message` whose `source` is `agent` — a teammate's report or a task notification the Claude
CLI filed as a user turn, reduced by the device to who said what — is not the person's side of the
conversation, so it is not drawn in their bubble at all. `blocks/ItemView.tsx`, which gives every
event its row, sends it to `AgentMessageRow` instead of `UserMessageRow`: a bubble on the left,
where the agent's own words are, fainter than a reply and in a quieter grey, captioned "from another
agent" over it (`chat.fromAgent`; the terminal caption is `chat.fromTerminal`, "terminal", and both
are translated). `UserMessageRow` keeps only the person's own messages and has no variant left for
an agent to borrow. `Trigger` is one exported union for `source` and `turn_started.trigger` —
`remote | terminal | queue | agent` — and nothing in the stores switches on it beyond the type, so
an `agent`-triggered turn behaves as a terminal one. The mock's terminal Claude session carries one
such message, so the block and the bubble can be compared on one screen; the optimistic-send
reconciliation only ever matches `source: "remote"`, so an agent row is never mistaken for the
browser's own echo.

These are the agent's workings rather than something written to the person, so **Simple does not
draw them**, and the jump-to-latest count does not count them there. `isDrawnAt` in
`src/stores/timeline.ts` is the one function both follow from. They are all that Simple leaves out:
the agent's steps it gathers into shorter lines instead (§ "Behaviour worth knowing", **The
transcript is rows**).

## Paused by the usage limit (A35)

A Claude Code, Codex or Antigravity (A64) turn the vendor's five-hour or weekly window ended closes
with `stop_reason: "error"` and `limit {window_minutes, resets_at}`, and the device schedules a resume
for a minute after the reset when the account has asked for one; the switch's sentence in Settings
names those three agents. Four surfaces carry it, and one small pure module carries every word.

**The switch is the account's, not the browser's.** `src/stores/preferences.ts` holds
`Preferences | undefined`: `hello.preferences` seeds it, a `preferences.updated` frame replaces it,
and a change is written with `PATCH /api/preferences` and rolled back if the gateway refuses.
`undefined` means a gateway older than A35 — not "off" — and Settings then draws the switch disabled
with "Your gateway does not offer this yet." as its row's sentence rather than as a choice that could
be made. The store
joins `signOut()` like every other store that holds something of an account's. Everything else in
Settings is still local to the browser in `stores/settings.ts`; this one row is the exception, which
is why it lives in its own store rather than in that one.

**The notice stands over the composer.** `ChatNotices` draws `ResumeNotice`, a strip of glass, in
the dock at the foot of the conversation whenever `session.resume` is set, and nothing else changes
there: the session's state is `idle` and its mark has no ring, because the pause is what the notice
is for. It reads "Paused by the usage limit · resumes 3:50 PM", with "about" when the device
estimated the time and "second try" / "third try" appended from `attempts`. **Change** opens a
popover holding one `datetime-local` field prefilled with `at` and bounded to between a minute and
eight days away; the form is `noValidate`, so the refusal is this app's sentence rather than the
browser's own bubble, which no two browsers word the same. **Cancel** sends `session.resume_cancel`
at once, with no confirmation. Both answer with the session, and nothing is guessed in between: a
failure leaves the notice where it was and says why. The session's row says it too, in the sidebar
and on the Sessions page, "Out of quota, back at 3:50 PM", or "back about 3:50 PM" for an estimated
time (`sessions/activityLine.ts`), from the same `resume`.

**The timeline says what happened.** `TurnEndRow` draws a `limit` end as a quiet line with a clock —
"Ended at the usage limit · resets 3:50 PM", and without the time when `resets_at` is null — rather
than as the red "Turn failed" an ordinary `error` stop gets. `ResumeRow` draws the device's steps in
the same voice, and `fired` draws nothing at all: `isRenderable` in `stores/timeline.ts` drops it
before it becomes a block, because the moment of resuming is the prompt in the person's bubble. That
prompt is a `user_message` with `source: "resume"`, drawn by `UserMessageRow` under the caption
"Sent for you after the limit reset", and a `turn_started` with `trigger: "resume"` moves the
session exactly as a remote turn does. None of these are the agent's workings, so Simple leaves none
of them out, but it tells the stop in one row.

**At Simple a stop is one row** (`src/features/chat/limitStop.ts`). `withLimitStops` goes over the
rows of that level and puts into one `LimitRow` a `limit` end, the agent's own error right before it
and every time the device set right after it, `scheduled` or `rescheduled`, of which the last one
counts. `blocks/LimitRow.tsx` draws it as a step's line with a clock, which wraps instead of being
cut, in the sentence the sidebar has (`limitStopText`), and it opens to the lines it stands for
where there are more of them than the end of the turn. The place decides and not a `code`, which no
device sends with the agent's words about the limit: what a turn failed with is the last thing sent
before its end. An error before that one joins it only if it says the same or has the code
`rate_limit`, and one whose code names something else never does. One with anything drawn between it
and the end keeps a row of its own, as does a resume that was `cancelled` or `dropped`.

A screen reader hears the stop once, in that sentence (`LimitWords.tsx`): a second after the end of
the turn, when the device has set its time, and not for a stop that was there when the conversation
opened. So that the vendor's words are not heard before it, an error that may turn out to be the
limit (`mayBeLimit`) is no alert while its turn goes on, for ten seconds at most, because a device
looks up when the limit resets before it ends the turn (`blocks/ErrorRow.tsx`). Detailed keeps every
row and reads the error out at once. `tests/limitStop.test.ts` holds which blocks share the row, and
`tests/limitRow.test.tsx` what it says, what it opens to and what is heard.

`src/features/chat/resume.ts` is the one place the words and the bounds live: `timeText` (the
viewer's zone, the clock face of the interface language, the date added when it is not today),
`resumeNoticeText`, `limitEndText`, `quotaResumeText` (the sentence the lists and the conversation
share), `limitStopText`, `resumeRowText`, `resumeBoundError` and the two `datetime-local`
conversions, which go through the local calendar rather than `toISOString` so the field never shows
a UTC minute. All of it is pure and takes the clock as an argument, so `tests/resume.test.ts` reads
a fixed afternoon rather than whatever time the suite runs at.

## A red dot and the app icon badge (A47)

The ruling is `docs/DESIGN.md` § "A blue dot for a session that stopped and waits for you"; the wire
is `Session.unseen`, `session.seen` and `rc.badge` (PROTOCOL §4.4, §6.2, §3.7). The mark is the
gateway's. The app never sets or clears it: it draws what the last `hello`, `session.updated` or
subscribe reply said, and it tells the gateway when the person has looked.

**The dot.** `src/features/sessions/UnseenDot.tsx` draws it on the row of every session whose `unseen`
is true, on the Sessions page and in the chat sidebar alike, because both draw `SessionLine.tsx`. It is
the `.unseen-dot` of `sessionLine.css`: `--unseen-dot` wide, in `--unseen`, the blue of something new to
read, at the end of the row's second line. The dot itself is `aria-hidden`; the row's link names a
hidden sentence beside it with `aria-describedby`, so a screen reader hears the row and then "not yet
opened" / "未查看" (`strings.sessions.unseen`), never the words in the middle of the row's name.

**Telling the gateway.** `src/features/chat/useFrontConversation.ts`, which `ChatPage` calls, knows
when the conversation on screen is in front of the person: `src/lib/useInFront.ts` is true while
`document.visibilityState` is `visible` and `document.hasFocus()`, read again on `visibilitychange`,
`focus` and `blur`. While it is, the hook calls the sessions store's `markSeen`, which holds the
protocol's rule: `session.seen {session_id}` goes only while this tab's copy says `unseen`, once per
session at a time (a module-level set that `reset()` empties), and a failure is swallowed. The hook
asks on every occasion the ruling names — the conversation opening on a page in front, the page
coming to the front with it open, a `session.updated` marking it while it is on screen — and when the
socket comes back, since a `hello` may bring the mark. Nothing clears the copy but the gateway's own
`session.updated`, so a request that failed goes again the next time one of those moments comes;
there is no retry timer.

**The conversation in front draws no dot.** `src/stores/front.ts` holds the key of the conversation
in front, or null: `useFrontConversation` sets it while the page is in front and takes it back when
the page leaves the front or closes. The sidebar leaves that row's dot out and the badge does not
count it, so a turn that ends while the person watches never draws a dot or moves the icon's number,
not even for the round trip of its `session.seen` — which is what "a session already on screen when
its turn ends never gets one" asks of the screen. With the window behind another, the same row shows
the dot until the window comes back. This is the one place the web draws less than the copy says;
the copy itself stays the gateway's.

**The badge.** `src/push/appBadge.ts` is the one place that calls the Badging API: `showAppBadge(n)`
is `navigator.setAppBadge(n)`, or `clearAppBadge()` at zero, and nothing at all where the browser
offers neither; a refusal — a page that is not installed, badges switched off — is swallowed.
`src/push/useAppBadge.ts`, called from `App`, keeps the badge at `countUnseen(sessions, front)`, the
sessions with the mark that are open and held, less the conversation in front, from the moment the
sessions store is `loaded`, so a badge the service worker set from a push stands until the page has
the account's list. `signOut()` clears it, and the service worker sets it from every push's
`rc.badge` (§ "Push and the service worker").

**The mock** behaves as the gateway. `mock/unseen.ts` holds the rule — working is `starting` or
`running`; waiting is `needs_approval` or `needs_input`, or `idle` or `readonly` with a control other
than `none` — and `moveState` is the only way `server.ts` changes a session's state, so every
scripted `status`, the takeover and the close go through it: working to waiting marks, working again
clears, any other move leaves the mark as it was. `clearMark` serves `session.seen` and the close,
which archives. The field travels only while it is true, as the protocol's own fixtures carry it.
`session.seen` answers `{}` and then, when there was a mark, sends `session.updated` to every socket
of the account; another account's session and an unknown one are `not_found`. `ses-vite` starts
marked, so the dot and a badge of 1 are there on the first sign-in.

Tests: `tests/unseen-dot.test.tsx` (the dot on both lists, its line, its description in both
languages, the conversation in front, the CSS that places it), `tests/session-seen.test.tsx` (when
`session.seen` is sent and when not: opening, focus, visibility, a mark arriving on screen, the
socket coming back, one at a time, a silent failure and the next occasion, the front store),
`tests/app-badge.test.tsx` (the count, the Badging API through a fake `navigator`, the hook, the
conversation in front, sign-out), `tests/service-worker.test.ts` (the badge from a push, the `badge`
kind), `tests/mock-unseen.test.ts` (the mock's rule over the whole state table),
`tests/ws.test.ts` (the request's frame against its fixture), `tests/signout.test.tsx` (the
conversation in front forgotten) and `tests/protocol-fixtures.test.ts` (the A47 fixtures).

## Push and the service worker

`public/sw.js` is registered in production builds only. It is network-first for navigations,
cache-first for hashed assets under `/assets/`, and bypasses `/api`, `/ws`, `/install.sh`,
`/dist/` and the MCP connector's `/mcp`, `/oauth/` and `/.well-known/` (A71), which a person may
open in the browser to check the address. `/connect` is one of the app's pages and is not bypassed.
Only successful same-origin responses are cached, so a gateway error page never becomes the
offline shell, and neither does the 404 for a hashed asset a deploy removed. A push payload carries only a device name and a reason; clicking the notification
focuses an open tab or opens `/sessions/<device_id>/<session_id>`.

The line the notification shows is `rc.title`, which the gateway writes in full; the worker's own
`TITLES` table is the fallback for a payload that carries none, and it knows the three A35 kinds —
`limit_reached`, `resumed` and `resume_dropped` — alongside the four older ones. A kind this build
has never seen still says a device needs attention and still deep-links to its session, so a tab
left open across a gateway upgrade keeps working. `tests/service-worker.test.ts` evaluates `sw.js`
against a stand-in `self` and drives both handlers, because the file is plain JavaScript the browser
loads on its own and nothing else in the suite would reach it.

Every push also carries `rc.badge` (A47), how many of the account's sessions that are open and held
have the red dot, and the worker sets the installed app's icon from it
(`self.navigator.setAppBadge`, cleared at zero) beside the notification, which is how the number
holds while no page of the app is open. A payload without a whole, non-negative count leaves the
badge alone, a browser without the API shows the notification as before, and a refusal never stops
it. A push of kind `badge` changes the count and shows nothing; the gateway sends that kind to APNs
only, but it means the same here.

## Accounts

Every person on a gateway has an account (A24), and what an account sees is its own: its devices,
their sessions, its pairing codes. The app never has to filter anything — the gateway answers only
what belongs to the caller — so the work here is the three screens the amendment adds and one rule
about what this browser remembers.

**Signing in** asks for a username and a password. The username is remembered in `localStorage`
under `rc.username` and prefilled next time, so the second sign-in is the password alone;
`localStorage` is already scoped to the gateway's origin, which is what makes one key enough.
A `403` reads "This account is disabled." and a `401` says only that one of the two was wrong.
`LoginPage` is the only screen that reads `GET /api/health`'s `auth.registration_open`, because it
is the only screen that offers **Create an account**: the link appears under the button when the
gateway takes registrations, swaps the card for username, password and **Create account**, and puts
"Sign in instead" beneath it. Registering is a sign-in. A refusal is worded from its status —
`409` taken, `400` the username and password rules, `403` registration closed, which also removes
the link.

**Settings' sections.** `features/settings/SettingsPage.tsx` is the page: its sections are
`sections.ts` (General, Voice, Connected apps while the gateway serves their list, and Account), routed under `/settings/*` — `/settings`
itself is the index, an address ending in `/` names the same section, and an address that names no
section leads back to it. The page is the nav
(`SettingsNav.tsx`), the section, then the footer caption (`SettingsFoot.tsx`), in that order at
every width, so the caption is read and tabbed to last; the narrow screen's list of sections is
`SectionList.tsx`, and each section's title with the way back to the list beside it, a `DiscLink`,
is `SettingsSection.tsx`. Which shape a screen gets — the nav beside the section wider than 760 px
with the caption under it, the list and a section alone at 760 px and below — is `settings.css`'s
alone; nothing measures the window, and nothing is drawn out of the order it is read in.

**The Settings header and the Account section.** The header (`features/settings/IdentityHeader.tsx`)
says who is signed in and where: the initials and the gateway host come from `lib/identity.ts`, the
one rule the account button and its menu use too, and the connection dot's tone from
`connectionTone.ts` (green for an open socket, pulsing amber while it connects or reconnects, grey
otherwise; a browser the gateway refuses is signed out, so the ruling's red never arises here). It
opens the Account section (`AccountSection.tsx`), and on a narrow screen it is also the list's first
row, leading there. Under it `AccountGroup.tsx` draws the rows that account has, and they are
independent because the gateway's own rules are. The **Sign-in** group holds how the account signs
in and nothing else: **Change password** (a modal asking the current password and the new one, with what a password has
to be under the second; a `401` reads "That is not your current password." under the first), which
appears for every account except the built-in `admin`, whose password is the gateway's `RC_PASSWORD`
and which `POST /api/password` refuses by username, so `admin` has no Sign-in group. The group after it has no caption: **Users** for the admin role, so a second account created
with the admin role gets the password and Users both, and **Sign out**, which asks first
(`ConfirmDialog`), with the row's own sentence as the dialog's body. Change password is in this one
place in Settings.

**Settings' cards and rows.** `SettingsGroup.tsx` is a card of flat glass (`.group-card`, `ui.css`:
8 px of padding, a corner of 26 px, its rows' 18) under its caption (`.group-title`), when it has
one. The caption, the identity header and the sentence over the connected apps are set in by the
card's padding and the row's, so they start where the words in the rows do, and
`tests/SettingsPage.test.tsx` holds the caption to it. Every row is `SettingsRow`,
`SettingsActionRow` or, in the list of sections, `SettingsLinkRow` (`SettingsRow.tsx`): a title, one
sentence, the control at the trailing edge, no hairline; a state — push blocked or unsupported, no
polish model, no transcription, a refused preference — replaces the sentence and disables the
control rather than adding an element. None is said before it is known: what the gateway lacks waits
for the socket's first frame (`helloAt` in the connection store) and what the browser cannot do for
the browser's answer, and until then the row keeps its ordinary sentence and only its switch waits.
A row that is a target passes a press on to its control. A press in a menu's list is not one: the
list is drawn on the body, yet React carries the press up to the row, which would open the menu
again. At 640 px and narrower a row whose control is a segmented control, a menu or a button is a
grid: the title and the control on one line, the sentence across both under them.

**Signing out empties the tab.** `signOut` in `src/stores/signOut.ts` is the one place that knows
the list: it closes the socket, puts the connection store back to what no `hello` has confirmed
(`stt`, `polish`, the gateway version and the protocol number included, so the composer never offers
a capability this account has not been told about), and calls `reset()` on every store that holds
something of an account's — chat, drafts, outbox, answers, commands, sessions, the
conversation in front (A47), devices, users — and clears the app icon's badge, which counted that
account's sessions (A47). `App`
calls it both for the Sign out button and for a `4401`/`4403` close. Before this, all of it stayed
in memory until the page was reloaded, including the value typed into a question field whose own
placeholder says it is not stored; on a shared browser the next person had it. The device and
session lists go with the rest, so the landing rule waits for the new account's `hello` instead of
deciding from the previous account's list. Closing the socket refuses whatever is still out, and
nothing that comes back then is written into the emptied drafts (`draftsEpoch` in
`stores/drafts.ts`), where the next person would find it.

**A tab whose browser is signed in as somebody else becomes theirs.** The tabs of a browser share
one cookie, so a tab that slept can find, when it is back, that another one signed its person out
and somebody else in. It compares whom the gateway names, in `hello` and in the answer to
`GET /api/session`, with whom it was signed in as (`handOverTo` in `stores/auth.ts`). Where that is
somebody else, nothing of the `hello` is applied, or the computers of the one would stand beside the
unsent words of the other, one press from being sent there, and what the first had chosen in
Settings would go up into the account of the second. The tab draws nothing (`layout/Handover.tsx`),
is emptied by the same `signOut`, asks the gateway who is signed in and starts over as theirs;
nobody is signed out by it. An address of something of the last person's, a conversation, a computer
or a `/pair` link, is left for `/`: such a link would add their computer to the new account.
`tests/other-account.test.tsx` holds it.

**`/users`** is `src/features/users/`, gated on the role in the auth store: a member who types the
address is sent to `/sessions` before anything is fetched. It is drawn with Settings' own cards and
rows. The registration switch sits at the top on a card of its own, answers a press anywhere on its
row before the `PATCH /api/registration` lands, and goes back if the gateway refuses it. Until the
gateway has said how it stands (`registrationOpen` is null) it cannot be pressed, and `Loading` is
in the place of the list; a list that could not be read is an error, with no empty card under it.
An account's row carries the username, and under it the role, the state, the device count and the
last sign-in as a relative time, or "never signed in" (还没登录过), with a dot only between two of them
on one line (`.facts`). Its three actions are behind the "…" a device's row has
(`components/RowMenu.tsx`); the `admin` row is given no menu, because none of them is allowed.
Delete names what goes with the account ("…and its 2 devices"). Every dialog says its own refusal,
read from `error.code` by `userErrorText` in `src/lib/accountErrors.ts`: a taken username under the
username when an account is added, a password the gateway will not take under the password when one
is reset, and the rest at the end of the form. A reset sends the password alone and is told its rule
alone; an account that is added can be refused for its name or its password, so there both rules are
said. `conflict` means a taken username on `POST /api/users` and a refusal to touch `admin`
everywhere else, so each caller supplies that one sentence. The list is `src/stores/users.ts`:
nothing pushes accounts over the socket, so it is whatever the last `GET /api/users` said, and every
write re-reads it.

**The app's own preferences belong to the account, not to the browser.** The settings store
persists under `rc.settings.<username>`, and `readSettingsFor` in `src/stores/settings.ts` points
it at the signed-in account whenever that changes — `App` calls it from the auth store's username,
in a layout effect, so the first frame an account is drawn in already has its own choices.
The persist `merge` lays the defaults under whatever was stored, so an account that has chosen
nothing reads the defaults rather than inheriting the last person's language, polish choices or
timeline detail. The login screen, where nobody is signed in, keeps its own key, `rc.settings`.
Nothing of this reaches the gateway.

## Behaviour worth knowing

- **A draft belongs to its session** (`docs/DESIGN.md` § "The composer"). The words and the files
  live in `src/stores/drafts.ts`, keyed by `<device>/<session>`, for the tab's life and no longer;
  the composer reads the entry its session names and writes back to it. The chat route keeps one
  `ChatPage` across a switch, so `ChatPage` also gives `<Composer>` the session key as its React
  `key`: that is what remounts it, which is what ends a dictation with the session it was spoken for
  — `useVoice` tears the microphone and its sockets down on unmount, and the words it had already
  recognised are in that session's draft. Nothing typed for one session can reach another, and a
  question waiting in the session being opened never sees the words meant for the one being left. A
  refused send hands the words and the files back to the session they were meant for, and the reason
  waits in the store with them (`takeBack`, `refused`), because the page that sent them may be left
  by then: whichever page opens the conversation says it over the field. A slash command, an answer
  typed in the field and a queued message on its way back into the line do the same. Where the words
  of what comes back go is `refill` in `src/stores/returned.ts`: behind what other refused sends
  brought back, as long as that stands there as it came, and in front of everything written since,
  with an empty line between any two. A slash command goes behind that (`command`, which
  `useComposerSend.ts` says of it), and does not count as brought back there: in front it would be
  run with those words for its argument. So a message goes in front of what came back before where
  that begins with `/`. The cases are the list `refused` in `fixtures/interface/composer.json`. Its
  files join those of the draft up to what its computer takes (`thatFit` in `attachments.ts`: 100 of
  any size, or 8 of 6 MiB where its client is from before A78), and "At most 8 attachments.", or 100,
  says that some were left out. The reasons are a list, in which each stands once and goes by itself when it is
  over. All of them go, on the page as in the store, with the first change to the words that came
  back (`changesReturned`) or with a file that did and is taken out. Writing on behind the words is no
  change, on their last line either. A command that went behind the person's own words is remembered
  by itself (`returnedCommand`), so changing those is none either, and changing the command is one. The
  cases are the list `reason` beside the other. Where nothing came back a line stays over whatever is
  typed, that a file could not be read for one, until it is dismissed or something is sent. What comes
  back while a queued message is edited goes to the draft that is set aside for that time, by the same
  rule. The reason is then said by the open page and not kept, as it is over newer words for a send
  that brings nothing back, an answer picked on its card.
  The page of a new session is simpler: its lines, a refused start's among them, go with the next
  edit whatever it is, for nothing comes back there. The words never left the field.
  `tests/drafts.test.ts`, `tests/returning.test.ts` and `tests/session-drafts.test.tsx` hold this.

  **The person goes on writing where they were.** The field's words are React's to set, and a
  browser puts the caret behind the last of them whenever they are. `useReturns.ts` reads the
  selection right before the store takes something back, while the field still shows what it held,
  and sets it again once the new words are drawn, moved on by what came in front (`placeAfter`),
  with the part of the words that is in sight. It does so only in a field that has the focus,
  because Safari moves the focus to one whose selection is set (WebKit bug 224425). A press of Send
  is not taken for `PRESS_GUARD_MS` where something was in the field before.
  `src/stores/returning.ts` keeps what comes back while the open field is not free: an input method
  composes in it, a dictation runs, or its words or the model's are still to come. `letIn` ends the wait when the field is free or its page has gone; `clear`,
  `clearText` and `beginEdit` end it at once, so that what waited is in the draft behind a message
  that is sent. A polish finds the dictated words at the end of the draft, and Undo the model's,
  whatever has come back in front of them.
  `tests/composer-returns.test.tsx` holds this.
- **The Enter that confirms an input method's text is not Send** (`docs/DESIGN.md` § "The
  composer"). `src/features/chat/useImeGuard.ts` owns the composition state the composer's two
  Enter handlers ask before sending. Chrome and Firefox mark the keydown itself (`isComposing`),
  and the composition events bracket it. WebKit — Safari on the Mac and on iOS — fires
  `compositionend` *before* the keydown of the Enter that confirmed the text, with `isComposing`
  already false (WebKit bug 165004), so that keydown alone cannot tell; both events come out of
  one key press, dispatched synchronously in one task, so the hook lets a composition that ended
  in the current task keep the Enter that follows it and drops the claim on a zero timer before
  the next task. A microtask would not do: React's delegated `compositionend` listener returns
  before the keydown is dispatched, and the microtask checkpoint runs between the two. Under a
  Chinese IME the bare `isComposing` check sends on the confirming Enter, and a send can still slip
  through with the claim in place, so the order is not the same everywhere — and the same-task
  claim cannot see a keydown that lands *before* its compositionend. A plain Enter therefore does
  not send at once: `sendUnlessComposing` runs the send `SEND_DELAY_MS` (60 ms)
  later, and a `compositionstart` or `compositionend` arriving in that moment cancels it. The
  command menu's Enter takes the same path, so a command runs a moment after the keystroke; the
  tests wait for it. `keyCode === 229` joins the checks for good measure.
- **An overlay arms its focus once.** `useOverlay` in `src/components/Modal.tsx` — the effect behind
  `Modal` and `ConfirmDialog` that focuses the first control, holds the page still, listens for
  Escape and gives focus back on close — keeps the latest `onClose` in a ref and depends on `open`
  alone. A parent that re-renders with a new inline `onClose`, as every list page does on each
  session update, therefore neither moves focus nor ends an input method's composition, and Escape
  calls the latest callback. A dialog that wants focus somewhere later puts it there itself: the Add
  device modal moves it to the one-liner's Copy when a code arrives, a new one included.
  `tests/Modal.test.tsx` holds the effect and `tests/AddDeviceModal.test.tsx` the dialog.
- **Tab stays in a dialog** (`src/components/keepTabIn.ts`, from the same effect). The browser would
  go on from its last control to its own bar, and back from its first to the page behind. In between
  the order is the browser's, and an unseen stop on either side of the panel passes the focus on: to
  what the browser has passed over on its way there, or else to the panel's other end. Safari passes
  over every button by default, and always over a text that scrolls, which is lent a `tabindex` for
  as long as it has the focus. So in every browser a text too long for the window has its turn, for
  the arrow keys, and the dialog wears the ring then. A list opened in the dialog comes after its
  last control, the dialog has the focus itself while nothing in it can be pressed, and Tab back
  from the browser's bar comes into the dialog. `tests/Modal.test.tsx` holds it.
- **The page under a dialog does not move** (`src/components/holdPage.ts`). It does not scroll while
  one is open, which takes its scroll bar away and would shift everything on it sideways, and back
  as the dialog closes. So the room the bar took is kept clear as `--page-bar`, by the page
  (`base.css`) and by the two things placed from the edge of the window, the call's panel and the
  notice of a replaced build. It is measured, because a zoomed page rounds `innerWidth`; where bars
  lie over the page there is none to keep. Dialogs over dialogs hold the page once, and it is free
  when the last of them has closed. It is not `scrollbar-gutter`, which would leave a stripe the
  shade does not cover. `tests/Modal.test.tsx` holds it.
- **Escape closes the top overlay alone.** Dialogs, popovers and the panels under the
  conversation's header share one stack (`useEscapeLayer`, `src/components/escapeLayer.ts`), so
  Escape in a list opened in a dialog closes the list, gives focus back to its trigger and keeps the
  dialog and what was chosen in it; the next Escape closes the dialog. The voice assistant's panel
  is not in it: the page goes on beside that one, so Escape is the panel's only while the focus is
  in it.
- **Settings are the account's (A41).** `src/stores/settings.ts` keeps its shape, because the
  rest of the app reads it, but for five of the six preferences of A41 — interface language,
  polish on/off, model and strength, timeline detail — it is the cache of the account's value, not
  the source; the sixth, `stt_language`, is the iPhone's since A44 and the web neither holds nor
  writes it. `src/stores/preferences.ts` hands `hello.preferences` and every
  `preferences.updated` to the settings store (`fromHello`, `fromAccount`), which applies a field
  only when it differs, so a frame that echoes the store's own write changes nothing and writes
  nothing back; the five setters write locally and then `PATCH` that one field through
  `src/stores/preferenceWrite.ts`, the one place that talks to `/api/preferences`; right after
  `hello`, a field the account has not set is written up once from the local value, so an account
  upgraded to A41 keeps what its first tab had. `src/stores/preferenceFields.ts` maps the wire
  names to the store's and validates against the schema's word lists, dropping anything unknown.
  `collapsedDevices` and `archiveExpanded` stay local. A gateway without `preferences`, or without
  the five fields, leaves the store as it was. `InterfaceLanguage` and `TimelineDetail` live in
  `src/protocol/types.ts` now, being wire values. The mock stores preferences per account and
  broadcasts to every socket of it (`mock/preferences.ts`), so two tabs of one account stay in
  step.
- **The transcript is bounded.** `MAX_TIMELINE_ITEMS` in `src/stores/timeline.ts` caps a live
  timeline at 3 000 rows: past it the oldest go, `oldestSeq` moves forward with them and `dropped`
  counts them, which is how the chat store knows to set `historyHasMore` again — scrolling back
  pages them in as ordinary history. A page the reader asked for by scrolling is never capped, or
  paging back would fetch the same events for ever; the rows a repair merges in at the tail are
  capped like live ones. `useChat.close` stamps a conversation with the
  order it was left in and keeps the three most recently closed; the rest are dropped with their
  slash-command lists, and a conversation that is open — `close` runs on every reconnect too — is
  never among them.
- **Every sentence a person reads comes from the string tables.** `lib/ws.ts` and `lib/gateway.ts`
  mint their failures with a code and an empty message, and `errorText` in `src/lib/errors.ts`
  turns the code into a sentence, falling through to the caller's own fallback when it knows none.
  The composer's two catch blocks go through it like every other surface; they used to render
  `err.message`, which for the app's own failures was English nobody could translate ("not
  connected", "no reply from the gateway", "connection lost").
- **A dictation ends when the composer stops taking one.** `useVoice` watches `enabled` and lets go
  of a run already in flight, so a terminal taking the session back closes the microphone instead of
  leaving it to stream audio to the gateway for the life of the tab. The words already recognised
  stay in the field. A device that goes offline ends no dictation (§ "Voice"). `SttSocket.start()`
  has a five-second connect timeout, and `cancel()` rejects a connect still waiting, so a gateway
  that accepts the TCP connection and then says nothing cannot leave the composer in `starting` with
  Done disabled.
- **A file goes up whole, however large** (A78). To a computer with `Device.uploads` nothing of a file
  is read when it is picked: the draft holds the `File`, and once the message is sent `lib/bringFile.ts`
  reads it a piece at a time, from 16 KiB to 512 KiB and up to eight at once, by how long the answers
  take, so that what is on its way stays within about a second of what the line carries and a Stop does
  not wait behind it. `stores/uploads.ts` has what is on its way, by the message's id, and `UploadLine`
  under the message shows it, with Cancel. A lost connection, a computer that is offline and a `timeout`
  only pause it: the computer is asked how much it has. The page has to stay open; a tab that is closed
  or reloaded meanwhile is asked about by the browser. `web/tests/upload*.test.*` cover it.
- **A file has its place in the draft before it has been read** (`useAttach.ts`, `attachments.ts`).
  A picked or pasted file is among the draft's files at once, as a `FileToCome` without its data,
  and each is read by itself, so a slow one holds up no other and they keep the order they were
  picked in. That object is the place: what has been read goes where it is found, in the field's
  draft or in the one set aside for a queued edit (`fileRead` in `stores/drafts.ts`), and nowhere if
  it is gone, because the file was taken out, the edit was cancelled or the account signed out.
  `ComposerFiles.tsx` says "Reading…" (正在读取…) where the size will be, 400 ms late, since most files
  have been read by then. Until all are, the round button holds a spinner named "Reading the files…"
  (正在读取文件…), and neither Enter nor the shortcut sends or starts anything; an answer carries no files
  and waits for none, an input of the past waits for none of the draft behind it (§ "Walking through
  what was sent"), and the "…" offers Stop alone. A file that cannot be read leaves its place,
  and the conversation it was picked in says so over the field, whenever that is open
  (`fileFailed`). The cap of `MAX_ATTACHMENTS`, 8, is kept where the list is written and counts the
  files still being read, so two picks one right after the other cannot exceed it; one over 6 MiB is
  refused before it is read. In a conversation what a second pick has to say joins what the first
  said rather than replacing it; on the new-session page a pick, like a word typed there, first
  clears what was said before. `tests/files-being-read.test.tsx` holds this.

- **Where an open lands** is `src/layout/Landing.tsx`, the element behind `/` and behind the `*`
  fallback. It waits for the devices store's `loaded` — the socket's `hello` snapshot calls
  `replaceAll`, which sets it — drawing `Loading` on the `boot` canvas `App` draws while the session
  probe is out, and then navigates with `replace` to `/sessions` when the account has at least one
  device and to `/devices` when it has none. Deciding before the snapshot has synced would send
  every account to Devices for the length of a round trip. The rule runs once per open because the
  navigation unmounts it: somebody who then opens Devices on an empty account stays there, and a
  device arriving later moves nobody. `LoginPage` returns to `/` when there is nothing to go back
  to, so signing in lands by the same rule; a remembered `from` still wins, fragment and all (A23).
- **A different page opens at its top.** The pages share the document's scroll, so `usePageTop`
  scrolls to the top when a link or a redirect changes the address's first segment; the sections of
  Settings (one page), a list and what it opens, and Back and Forward keep the offset.
- **The session list** is one selector, `selectSessionLayout` in `src/stores/sessions.ts`. It
  filters on the device, the agent, the status and the search text, then returns one `DeviceGroup`
  per device that still has something to show: the device, whether the user folded it shut, its
  active rows, its own Archive and whether that Archive is open. The Sessions page and the chat
  sidebar read it through one hook (`features/sessions/useSessionGroups.ts`) and draw it with one
  component (`SessionGroups.tsx`), so the two lists cannot drift (the sidebar passes no status, as
  the filter's bullet below says); `tests/sessionLayout.test.ts` owns the rule. `docs/DESIGN.md`
  states it in full. What a session is doing changes every two seconds while a turn runs (A73) and
  moves no row, so the hook hands the selector the same sessions until something else about one of
  them has changed (`useSettledSessions`).
- **A session with no title still has a name.** `sessionTitle` in `src/strings.ts` turns an empty
  or blank `title` into "Untitled session", and the session row, the chat header, the chat sidebar
  and the search text `selectSessionLayout` matches on all read it, so an unnamed thread never
  draws a blank line above its meta and is still found by those words.
- **Collapse state** is two arrays of device ids in the settings store, `collapsedDevices` and
  `archiveExpanded`, persisted with the rest of the preferences under the signed-in account's key.
  Device groups are open by default, Archives shut. A non-empty search overrides both, and so does a
  status other than All states — either opens every device group and every Archive holding a match,
  without writing either array, and clearing the query or choosing All states hands the list back to
  what was stored. While either is on, the headers of those groups take no click: the group is open
  on screen whatever the click would store, so it would only flip the stored choice behind the
  user's back. `selectSessionLayout` says so with `DeviceGroup.revealing`, `SessionGroups` passes it
  on as `locked` to `DeviceGroupHeader` and `ArchiveGroupHeader`, and a locked header carries
  `aria-disabled="true"` and is drawn without the pointer and the hover ink, nothing else changed.
  There is no global "show archived" toggle: it only ever toggled the hand-archived sessions, which
  the collapsed Archive already hid, so pressing it changed nothing on screen.
- **Close** (A39, `docs/DESIGN.md` § "Close, then the Archive") is Close session in the menu of a
  row, in either list (`useSessionMenu.tsx`), a cross on the rows of the Sessions page
  (`SessionCloseButton.tsx`) and the last item of the "…" of a conversation's header, with one hook
  behind them all (`features/sessions/useCloseSession.tsx`). A `remote` session that is not archived
  has it, and a session a terminal holds where the device can quit its agent there (A61, § "Closing
  a session a terminal holds"). It sends `session.archive {archived: true}` — after a
  `ConfirmDialog` while the session's `dotTone` is `working`, at once otherwise — and the device
  answers with the session closed, stopped and unowned, which is what puts the row in the Archive. A
  refusal is said in the same dialog, which opens for it where nothing was asked. The store's
  `close` is the only caller of the frame; nothing else archives or unarchives from the browser.
- **The agent filter** is `agentFilter` in the sessions store rather than in a page, so the Sessions
  page and the chat sidebar always show the same slice. It is not persisted, and its options come
  from `selectAgents`, the agents the loaded sessions actually run, with the one that is chosen
  among them after its last session has gone. With fewer than two and none chosen it is not drawn.
  A25 turned it from a segmented control into a menu beside the device one: an "All" segment plus
  one per agent was 27 px wider than a 400 px viewport, and a menu holds any number of agents at any
  width. Its list shows each agent's logo and name (`AgentOption.tsx`), and the word over the list
  the name alone. The sidebar, where it cannot be chosen, says that it is on in the first line of
  its list, "Only Codex · Show all" (`chat/SidebarFilter.tsx`). Show all takes it off, and the line
  with it, so the focus goes on to the head of the list.
- **The status filter** is `statusFilter` in the same store, beside `agentFilter` and for the same
  reason: the choice outlives the page, so going into a conversation and coming back keeps it. It is
  not persisted either. Unlike the agent filter the chat sidebar does not read it: a conversation
  changes status under the reader's eyes, and a filtered sidebar would drop the row of the
  conversation that is open. Its rule, its mapping and its empty state are § "Filtering by status".
- **Five agents, each drawn as its own mark** (A25, A26, A64). `agentLabels` in `src/strings.ts`
  names Claude Code, Codex, Grok Build, pi and Antigravity, the same in both languages, and an id it
  does not know is drawn as itself. The mark beside or instead of a name is
  `src/components/AgentLogo.tsx`: one inline `<svg>` per agent with the vendor's published vector
  (Claude's from Simple Icons, OpenAI's knot from Simple Icons 15.0.0, which 16.0.0 removed, the
  Grok mark from LobeHub's icon set, pi's from pi.dev, and Antigravity's from
  antigravity.google/press, Google's arch in a viewBox cut square to its width),
  `fill="currentColor"`, in a box one em square sitting on the cap height of its line, so a logo is
  the size of the text it stands beside and inherits its ink. Where it stands for a session or heads
  a card it is `src/components/AgentDisc.tsx`, which can put it on a disc of glass and a ring round
  it: at the head of a session's row, in the conversation's title, on its last line and on the cards
  of a device's page. There, on the new session page, in the agent filter's list and in a device's
  row Claude's alone has a colour of its own, `--clay` (`tint`); everywhere else, the quota rings
  included, every mark is in the ink of its line. An agent with no vector falls back to the first
  letter of its id in the same box, which is what Cursor now gets (A26 withdrew it). The new session
  page and the agent filter's list say each name beside its mark; in a session's row, in a device's
  row and in the quota rings the mark stands alone, with the name in what a screen reader hears.
  Everything else reads the agent's own lists and draws nothing for an empty one: no permission mode
  beside the field, in a conversation or on the new session page, for an agent whose
  `permission_modes` is empty, no effort slider and no effort beside the model for one whose
  `efforts` is empty, so its word and its card read the model alone. No shipped agent is empty since
  A26 gave pi the three modes its extension enforces, so `tests/agents.test.tsx` holds those
  branches with an agent of its own that lists neither.
- **Popovers and menus** render in a portal on `document.body` and are placed against the viewport,
  flipping to the other side when the one asked for cannot hold the panel and clamping to the
  window's edges. Anchoring them to the trigger instead let a rounded list surface or a scrolling
  pane clip them. The geometry is pure and tested in `src/components/popoverPlacement.ts`; the
  layout effect in `src/components/Popover.tsx` applies it when the panel opens, on every scroll and
  resize of the window, and when what it hangs on or anything that stands in changes its size. A
  panel is kept inside the part of the window one can see: a popover, a panel placed beside its
  button, a row's menu and a tooltip all ask `visibleWindow` for it. It is as wide as the page
  beside a scroll bar that takes room, which `innerWidth` counts in, and as tall as the larger of
  two heights, because either can fall short of the window: the root's `clientHeight` stays the
  lower one after a phone's address bar has slid away, and `innerHeight` is only the part on screen
  while an iPhone shows the page enlarged, as it does for typing in a field of small letters. A
  panel opening upwards by the shorter of the two would lie over its button
  (`tests/visible-window.test.tsx`). A row's menu (`ContextMenu.tsx`) opens at the point of a
  right-click, a long press or the menu key, and from the row's More as every other menu does from
  its button: 6 px under it, or over it where the window ends, and never on it, because a second
  press there is to close the menu and would otherwise take the item that lay in its place. Two
  panels are placed otherwise. The one under the conversation's header stands beside its capsule in
  the page (`header/HeaderPanel.tsx`), so nothing has to place it, and the lists of the composer are
  placed by a box as tall as the glass, whatever stands over its row of controls (`--rise`), so they
  never open across the words being written.
- **A panel goes along with its button on a scroll, and closes once the window shows nothing of
  that** (`isOutOfWindow` in `popoverPlacement.ts`, for `Popover` and `useAnchoredPanel.ts`): the
  button has gone over the upper edge or under the lower one, or is not drawn any more. While a
  strip of it is left the panel stays; without it the panel would lie over the bar at the top, cut
  by the window's edge. The page stays where the reader has scrolled it to, because the focus goes
  back to the button without a scroll. So a key can press a popover's button that is out of the
  window: it comes back into the window first, and its panel opens beside it. A row's menu does not
  go along: it closes as soon as its row is scrolled. `tests/scrolled-away.test.tsx` holds the
  panels.
- **Dialogs and panels share one level.** Dialogs draw themselves on the body as well (`Shade` in
  `Modal.tsx`), wherever they were opened from, because a sheet of glass is the frame of everything
  fixed inside it and a dialog drawn in one would be no larger than the sheet. The two share the top
  level of the scale in `tokens.css` — `--z-sticky` 20, `--z-popover` 100 — and the one opened last
  is over the other: a list opened in a dialog is over the dialog, and a dialog opened from a panel
  is over the panel. Each asks where a press landed before it takes it for one outside: a dialog
  closes on a press on its own shade alone, and a panel stays open for a press in a dialog over it
  (`dialogPress.ts`).
- **A press outside is heard in one way** (`src/components/usePagePress.ts`), by a popover, a panel
  placed beside its button (`useAnchoredPanel.ts`), the one under the conversation's header and a
  row's menu. It is heard from the pointer, because a button that cannot be pressed keeps every
  mouse event from the page: a mouse or a pen as it goes down, and a finger as it is lifted, since
  one that goes down may be about to scroll. A finger the browser takes to scroll with
  (`pointercancel`) counts for nothing, and so does one that was down before the panel opened, as
  the one is that holds a row until its menu comes. `mousedown` is heard as well, for a press
  without a pointer, as assistive technology makes one. `tests/page-press.test.tsx` holds it for all
  four.
- **A picker reads its choice.** A `Menu` trigger, a filter of the Sessions page and each word
  beside the composer's field is named for what it is and then what it is set to
  (`strings.a11y.choice`): "Choose a computer, mac-studio-office, online", "Filter by status,
  Waiting", 选择电脑：mac-studio-office，在线. Its list is a `listbox` whose rows read their own words and
  mark the chosen one `aria-selected`, an "All" or Standard row included.
- **The model card** (A21) opens over the composer from the word that says what runs,
  "<model> · <effort>", with a small lightning before it while `session.speed` is set. It holds
  two rows. The first has the speed toggle at its leading edge — drawn only when `agent.speeds` is
  non-empty, lit while a tier is on, and cycling standard → each tier → standard through
  `session.set {speed}` where `null` is the standard speed — then the model name, the effort word
  and a chevron; tapping the name replaces the card's contents with the model list rather than
  stacking a second popover on it. The second row is the effort slider, one stop per `agent.efforts`
  entry. Three rules hold the card together:
  - **The word follows the thumb.** The live stop is the card's own state, so the word beside the
    model name changes as the thumb moves rather than when the device echoes the change. The value
    is only sent when the thumb is released: React's `onChange` fires on every step, so the commit
    listens for the DOM's own `change` on the element instead. A change from anywhere else — a
    `/model` in the terminal, another tab — wins over the position the thumb was left in.
  - **Dots and a thick track.** The pill is `.effort-track`, 28 px tall, filled to the thumb in the
    ink with one 5 px dot at every stop, and the thumb is a 24 px white disc. The native
    `<input type="range">` is kept for the interaction and the keyboard and drawn transparent on top
    of it, which every engine needs told separately (`::-webkit-slider-runnable-track`,
    `::-moz-range-track` and `::-moz-range-progress`). The fill and the dots live in a layer inset
    by 14 px, half a thumb and the 2 px it keeps to the pill's end, because that is the span the
    thumb's centre travels; `--fill` is the percentage across it. The lowest stop draws no fill at
    all — its rounded cap would be the only thing visible, peeking out around the white thumb.
  - **A width that never changes.** `SizedBox` in `src/features/chat/SizedBox.tsx` puts the card's
    name row and every `models × efforts` pair (`labelPairs` in `modelLabels.ts`) in one grid cell,
    the alternatives `visibility: hidden` and `aria-hidden`, so the box takes the widest of them,
    drawn exactly as the visible one is, and neither the chevron nor the card's edge moves while a
    level or a model is chosen. The model list takes the card's place at the card's least width, 254
    px. Measured, never guessed: a number would go stale the moment an agent renamed a model. The
    word in the row has no such box; it is as wide as what it says.

  The slider's accessible name is "Effort" and its `aria-valuetext` is the word, which a screen
  reader announces as "Effort, Extra high"; the toggle names itself "Speed, Fast" or "Speed,
  Standard", and the row's word says its tier in words where the eye has the lightning. An agent
  with no efforts draws no slider, one with no tiers draws no toggle, and the permission mode comes
  before the model in the row. Where the words do not fit, the effort goes first and whole, then the
  permission mode is cut short, and the model's name last (`composerWord.css`); a word whose effort
  has gone is marked by `wordFit.ts` and is no wider than what it still says. On a phone the blank
  at the two ends of the row goes before any of them: the words' cell reaches 8 px under the icon
  button at either side, which is the blank around its icon, and at 390 px "Auto-accept edits" and
  "Sonnet 5.6" are both whole beside a draft's "…" and the microphone. The button lies over that
  part and is pressed there as before. The round button and Take over are drawn to their edge and
  give nothing, and "Up next" keeps the room a finger needs. On a session a terminal holds (A17) the
  same word is there, with the lightning, as a value that opens nothing; its accessible name and its
  tooltip say that the terminal set it.
- **Every change made from the card is drawn at once**, except on a `shared` session, where the card
  waits for the terminal to take it (§ "Settings the device can type"). `ChatPage`'s `onSetOption`
  applies the patch to the stored session before `session.set` leaves (`applyOptions` in
  `src/features/chat/sessionOptions.ts`), so the lightning fills, the word changes and the model
  name switches on the click. The reply replaces it; a refusal shows the error and puts back only
  what the patch wrote, and only where it is still there (`revertOptions`): the summary has moved on
  meanwhile, its line alone every two seconds while a turn runs (A73), and an option may have been
  set again, here or at the terminal.
- **Devices update themselves; a person only retries** (A22, A36). Every row's menu has Rename, Show
  quota and Revoke, and **Retry update** only while an update has failed. `updateNotice` in
  `src/stores/devices.ts` is the one rule for what the row says about the client: "Updating…" while
  `update_state` is `updating`, "Update failed · <message>" for `failed`, nothing otherwise — the
  gateway asks devices to update on its own, so the app never says "Update available" and never
  shows a version. The message is the device's own and shown as it came, but for the one the gateway
  words itself when it has given up waiting, "the device did not come back", which is said in the
  reader's language (设备没有重新连上). The confirmation still names what Retry would install ("Update
  <name> to <version>? Its service restarts; sessions it drives are stopped."), from
  `config.client.version` read once on boot with the rest of `/api/config`; a gateway too old to
  name the version of its wheel leaves `client.version` out and the confirmation falls back to "…to
  the gateway's client?". Retry confirms first, then sends `device.update {device_id, build}` with
  the gateway's build, never the row's. It is disabled with a title saying why while the device is
  offline and when the gateway serves no wheel at all. A refusal the device sends back — a running
  session, a client installed from source — is not an `update_state`, so it is kept per device in
  the store's `updateErrors` and drawn in the same place until the gateway sends that device again.
  That there was no connection to send the Retry over is kept there only until there is one, and the
  row then says again why the gateway has the update as failed, with its Retry.
- **Add device asks nothing it does not need.** The modal has no macOS / Linux picker: the installer
  tells the two apart itself with `uname`, so the command is the same on both. The gateway still
  hands out `install.macos` and `install.linux` — the same string today — so a platform whose
  command really differs can be added without a wire change, and `installCommand` in
  `src/features/devices/AddDeviceModal.tsx` is the one place that picks a key. A command is drawn by
  `CommandLine.tsx` in parts that a line keeps whole: it breaks at its spaces and after the slashes
  of an address, never after a hyphen, where a browser would, and inside a part only where that part
  alone is wider than the line. The parts add no text, so what is selected and copied is the
  command.
- **Pairing has two ways in** (A23). The Add device modal mints a code as before and now carries a
  second block, "From your phone", with the one-liner the scan flow uses: the host asks the gateway
  for a claim token and prints it as a QR code encoding `<origin>/pair#<token>`. That command and
  the manual one under it are written with the address the gateway gives itself (`public_origin`),
  as the one it mints is, and with this page's until that is known. `/pair` claims that token with
  `POST /api/pairing/requests/{token}/claim` and then shows the handshake the modal shows, because
  the gateway mints the host an ordinary pairing code and `pairing.progress` follows it. Claiming
  spends the token, so `PairPage` claims once per token rather than once per mount — an effect that
  ran twice would answer its own first request with "This code was already used." Signed out, the
  login screen keeps the whole path including the fragment, since the token lives there;
  `rememberedDestination` accepts only a path inside the app.
- **Reconnect** backs off exponentially to 5 s, replies to `ping`, and treats 60 s of silence as a
  half-open socket. After a `1012` close — the gateway announcing a restart — it asks again every
  second, spread by 15 %, for 30 s before the usual backoff takes over, and a `hello` ends that
  window. Subscriptions are re-issued with the latest `since_seq`.
- **Close codes** 4401 and 4403 end the session and return to login; 1012 is the restart schedule
  above; every other code reconnects with the backoff.
- **When a connection counts as lost** is `lib/watchAway.ts`: after three seconds without one
  (`LOST_AFTER_MS`), counted from the first moment and through every try to make one. It is counted
  second by second, and only in one stretch in which somebody could be looking: a second that took
  two, because the page slept, or that ended with the page hidden begins the count anew, since a
  page that is back finds every timer due at once and its connection a moment later. `lostSince` in
  `stores/connection.ts` is when the connection was given up, or null. From then on a conversation
  has the sentence in a strip over its composer and `Loading` has it under its spinner, and a screen
  reader hears it once, from the one live region a page has for it (`components/LostWords.tsx`). The
  ring of a mark at work stands still (`data-still` in `MarkDisc.tsx`), and the time of a step, of a
  transcript's last line (`useElapsed.ts`) and of a session's row is counted no further than that
  moment. `tests/connection-lost.test.ts` holds the count.
- **Without a connection nothing leaves, and the page says just that.** A request made while the
  socket is not open fails at once with a code of the app's own, `disconnected` (`noConnection` in
  `lib/ws.ts`; the protocol has none like it), which reads "No connection right now. Try again once
  it is back." (现在没有连接，连上后再试。). That a device is offline is said only where the gateway has said so.
  Nobody got the request, so nothing is lost: the words are in the field again, an approval still
  waits on its card, a turn can still be stopped. That holds in a conversation the tab does not have
  as well, one that was opened while there was no connection or let go of because others were left
  since: a send, a Stop, a decision, an answer, a command, a removal from the queue and "Show
  everything" need only the session its key names (`sessionIdOf` in `stores/chat.ts`). A request
  that was out when the connection went fails without a reason, and each caller says what that
  means: that the turn could not be stopped, or that a message is unconfirmed. Once there is a
  connection the sentence is not true any more and goes by itself (`saysNoConnection` in
  `lib/errors.ts`): from what is kept with a conversation, open or not, which is the strip over its
  composer and the reason its draft came back with, from inside an open composer or the new
  session's box, and from a device whose Retry update could not leave.
  `tests/chat-page-connection.test.tsx` and `tests/device-page-connection.test.tsx` hold it.
- **"That device is offline." goes by itself as well, at the moment that computer is back**
  (`saysOffline` in `lib/errors.ts`): from what is kept with that computer's conversations, the
  strip and the reason a draft came back with, the new session's included where it is for that
  computer (`stores/connection.ts`), and from the lines inside an open composer
  (`features/chat/useIsOver.ts`). Only the change counts, offline in the list and then online. A
  computer that has just gone is still online there when it refuses something, and a refusal that
  comes after its return says that what was asked for failed all the same, so both of these stay.
  `tests/action-error.test.tsx`, `tests/chat-page-connection.test.tsx`,
  `tests/composer-offline.test.tsx` and `tests/computer-back.test.ts` hold it.
- **A hole is repaired, and a resync keeps the transcript.** `TimelineState` keeps
  `contiguousSeq` beside `lastSeq`: a live event that skips a `seq` is applied all the same and
  leaves `contiguousSeq` behind, and `useChat.repair` asks the device for everything after it
  (`session.history` with `after_seq`, A9), a page at a time and one request at a time, merging each
  page by block with `mergeMissed` — the newer copy of a block wins and keeps the place the block
  began. An event at or below `lastSeq` is a duplicate, or one that arrived behind newer ones; it is
  merged when it carries a block the timeline does not hold or a newer version of one it does, and
  dropped otherwise, a streaming fragment always; it never lowers `oldestSeq`, which only a page of
  older history moves — and the newest page sets to its own lowest `seq` (`mergeNewestPage`), whatever
  arrived live below it before it came — so paging back cannot skip the stretch between a stray row
  and the loaded rows.
  `ChatSession` holds the `seq` of the todos and queue snapshots applied (`todosSeq`, `queueSeq`),
  and a snapshot newer than the one held is applied even below the cursor, because history carries
  no queue event and a page can move the cursor over one still on its way. A `resync` leaves the rows, the todos, the queue,
  the older pages and the unconfirmed sends where they are and repairs from the cursor; only a
  conversation with nothing to keep, or more than five pages (`REPAIR_PAGES`) to join, starts again
  from the newest page. The events of a subscribe reply are applied with `applyEvents`, which does
  not look for holes, because after a device reconnect the gateway answers from the device's history
  and its numbers jump legitimately. After the newest page or a complete repair the timeline counts
  itself as read through the session's `last_seq` as it stood when the request left
  (`coverThrough`), because the device keeps no `status` or `meta` and the first live event after
  an idle conversation would otherwise look like a skip; a newest page sent beside a subscribe is
  counted through the `last_seq` that subscribe's reply carries as well, once both have answered
  (§ "Opening a conversation"). `chatFold.ts` holds the folds of
  state-only events (`foldChat`, `foldSession`), `chatQueue.ts` what goes into Up next and out of it
  between two snapshots (§ "Up next and editing a queued message (A43)") and `chatSync.ts` what a
  subscribe still owes, how a page is folded in and when the rows start again.
- **A conversation that cannot be read says so.** `ChatSession.historyLoaded` is true once the
  newest page was read, and `error` holds the sentence for the subscribe, the newest page or a
  repair that failed (an older page that fails stays silent: scrolling up asks again). What went
  down with the app's own connection has not failed, because nobody answered it: `error` stays as it
  was (`unconnected` in `stores/chat.ts`), and `ChatPage` opens the conversation again once the
  connection is back. While a first read is pending there are no rows and no last line, and
  `Loading` in their place (`isAwaited` in `chat/awaited.ts`): what live events bring meanwhile
  waits for the page, which would push it down as it came, and only what the person has said
  themselves stays in sight. `Timeline` shows `HistoryNotice` — the sentence and a Retry — after the
  last row when a read failed, with no last line under it where there are no rows or the computer is
  offline, which the notice and the field say already; "Loading earlier messages…" over rows alone;
  and "No messages yet" only once a read succeeded and found none, no repair is under way
  (`ChatSession.repairing`), nothing was just sent, no turn runs and the computer is online.
  `useChat.retry` subscribes afresh, which reads the newest page if none was read and repairs what
  is missing, whether live rows arrived first or not; a conversation that was read and has no rows
  owes the device nothing, so the next subscribe that works clears its failure. `useHistoryRetry`
  calls it by itself when the device comes online and, while it is online, after 2, 4, 8, 15 and 15
  s, with a schedule of its own for each conversation. `ChatSession.generation` counts the times the
  rows were started again, and a page of older history that was asked for earlier rows is dropped
  when it answers.
- **A tab older than the server keeps standing.** The gateway answers 404 for a missing `/assets/`
  file, and `vite:preloadError` marks the tab (`stores/staleBuild.ts`) when its payload is a failure
  to load a chunk, not a module that threw while it ran. Every lazy part sits in a
  `ChunkBoundary`, which draws it as `failed` — Markdown as plain text, a page as the blank canvas — and `StaleBuildNotice` floats a reload sentence with a Reload button over
  the page and over an open dialog. Nothing reloads by itself, because drafts live in memory only. A
  part fetched before anything draws it (`fetchAhead`) marks nothing when it does not come, since
  nothing is missing yet: whatever draws it asks for it again.
- **What draws the replies is fetched ahead.** The Markdown renderer is a chunk close to half the
  size of what the app starts with, so `App` asks for it as soon as somebody is signed in, and never
  for a visitor (`features/chat/markdownRenderer.ts`), or the first reply would stand there as its
  raw text until it came. A reply that is ahead of it all the same is its bubble alone for up to 400
  ms, though a screen reader has its text from the start, and then its raw text, which is also what
  stays where the chunk is gone. Once it is here the replies draw the component itself and not the
  lazy part, whose stand-in React would show for a moment even then. `tests/markdownAhead.test.tsx`
  and `tests/staleBuild.test.tsx` hold it; `tests/setup.ts` keeps the fetch out of the other tests.
- **Nothing is said of a list before it has come.** A page opened by its address is ahead of the
  computers and the sessions, which its own request or the socket's first frame brings. Until then
  it draws `Loading` (`components/Loading.tsx`): an empty place, and after 400 ms, by CSS alone, the
  app's spinner, with no visible word unless the connection is lost. The accounts, the entry page
  and a conversation ahead of its rows wait in the same way. That nothing is paired, that nothing
  matches and how many there are come with the list, and a session or a device is called gone only
  when the list has come without it. Both lists of sessions wait for the computers as well
  (`useSessionGroups`), because a group has its computer's name and says when it is offline, and the
  Sessions page asks for both itself; a device's row leaves its sessions out until they can be
  counted. A request for the devices that failed is an error and not an empty list (`loaded` in
  `stores/devices.ts`), and the socket still brings one. `tests/Loading.test.tsx` holds the
  stand-in, and each page's own tests its wait.
- **The transcript is rows** (`src/features/chat/timelineRows.ts`). A message, a card or a notice is
  a row, and so is a step an agent took. At Simple the steps of one kind that follow one another
  share a row, and so does all that is said of a stop at the usage limit (`limitStop.ts`). A step
  under way has none yet, because the transcript's last line tells it (`turnUnderWay.ts`), and a run
  of more than six rows of steps is cut to its last five under "N earlier steps" (`foldRows.ts`),
  never while the reader is further up. On the way down by "Back to latest" they count as being at
  the end already, since a cut on arrival would take the end away from under them. What the reader
  opened is kept apart from the rows, by the steps' own keys (`openedSteps.ts`), so it stays open
  when steps join a row, history comes in above it or the level of detail changes. A reply arrives
  in hundreds of small updates, so an update makes one new row object and leaves every other the one
  it was, and `RowList` hands React the element a row had for as long as the row is the same object:
  a word more at the end of thousands of rows redraws one.
- **One round button** (`roundFace` in `src/features/chat/composerState.ts`). Something to send
  makes it Send, or Answer while a question waits for the field; with nothing to send it is Stop
  while a turn is under way that the device can end (`canStop`); with neither it is Send at rest.
  While the turn waits on a card Stop stays and turns quiet beside it. Sending empties the field,
  and Stop comes up where Send was, so the button takes no press for 700 ms after it has taken
  another's place (`usePressGuard`), or the second half of a double click would stop the turn the
  first half started. A key held down presses it once, so an Enter that stays down on Send does not
  go on to Stop (`tests/composer-round-button.test.tsx`). While it waits it is a spinner whose name
  says for what: the last words of a dictation, the model's version of them, an edited message on
  its way back, a file still being read. While the button is Send and the turn can be stopped, "…"
  beside it (`SendMenu.tsx`) offers Stop and, where the draft can go, **Interrupt and send now**. A
  device that is offline can end no turn, so until it is back there is no Stop and no "…", only
  Send, which takes no press (`tests/composer-offline.test.tsx`). A lost connection to the gateway
  changes none of this: nobody can say then how the device is, and Stop stays
  (`tests/chat-page-connection.test.tsx`).
- **What came into the field by itself is not sent unread** (`useSendGuard` in `usePressGuard.ts`).
  Done, the spinner after it and Send are one button, and Enter is Send, so a double click on Done,
  or an Enter pressed again or held on it, would send the words as they arrive. For 700 ms after
  such an arrival nothing takes the press: not the button, Enter, Answer, Interrupt and send now or
  a new session's Start. An arrival is the last words of a dictation, the model's version of them or
  the news that there is none, a pointer that reached for the field while a dictation ran, since it
  may have been on its way to Done, and the draft that comes back when an edited queued message has
  gone. A press that is refused puts the end off to 350 ms after itself, if that is later, so a
  burst does not get through by going on. Typed words go at once.
  `tests/composer-done-twice.test.tsx`, `tests/usePressGuard.test.tsx` and
  `tests/start-dictation.test.tsx` hold it.
- **Stopping lasts until the turn ends** (`src/features/chat/useStopTurn.ts`). A device answers once
  it has taken the stop, and the turn ends a moment later, so the button spins and says "Stopping"
  (正在停止) from the press to that end, for the turn that was under way when it was pressed and never
  for one a queued message starts after it. A refusal lets go at once and is said over the composer;
  ten seconds after the device took a stop the turn has outlived, Stop takes another press; leaving
  the conversation, or losing its computer, lets go for good.
- **Sending** is always `mode: "auto"`; the device decides between send, steer and queue, and what
  the empty field says follows that decision (`composerPlaceholder`): "Keep going, it reads this
  after the current step", or "Keep going, this is sent when the turn ends". A screen reader calls
  the field by what it says at rest, whatever it says now (`fieldName`). Interrupt and send now
  is a separate, explicit action. Two go with `mode: "queue"` instead: an edited queued message, which
  goes back to its place (A43, below), and a slash command sent while a turn runs, which waits for
  its end (A85, § "Slash commands").
- **A send shows up immediately** (amendment A12). The app mints the `session.send` request id, and
  the device echoes it as the `user_message` block id, so the composer clears and the bubble is in
  the timeline in the same tick as the click — no waiting for the round trip. It renders dimmed with
  a quiet "Sending…" under it until the device's event replaces it under the ordinary replacement
  rule, so nothing moves and nothing is duplicated. The pending rows live in `timeline.optimistic`,
  apart from the device's blocks: they carry no `seq`, never move the replay cursor, always sort
  last, and survive a resync. `accepted: "queued"` moves the message into Up next, which stands for
  it until the device dequeues it under that id and it lands as an ordinary block (A43, below). The
  certain refusal of a first send, the want of a connection included, takes the row away, and what
  was sent comes back into the draft (above). "Sending…" turns into "Delivery unconfirmed" as soon
  as no answer will come, or after a minute without one, and a Retry starts over with "Sending…"
  (`pendingLabel` in `blocks/UserMessageRow.tsx`). A device that still mints its own block id is
  reconciled by `text` and `source: "remote"` instead, one row per event, and only against a live
  event numbered after the send (`afterSeq`, the timeline's `lastSeq` when the row was added): a
  page of history can hold an older message with the same words, so a page matches by id alone.
- **While a question is pending Send is Answer** (A20). The composer finds the pending `question`
  block with `selectPendingQuestion`, the field asks for the answer ("Type your answer"), and
  submitting sends `session.answer` rather than `session.send`: the draft becomes the free-text
  answer of the first question with no option selected, beside whatever the card holds for the
  others. Nothing is queued behind a question and no optimistic row is drawn, because an answer is
  not a message. The card's own working state lives in `src/stores/answers.ts`, keyed by
  `request_id`, so the card and the composer submit the same thing; the rules are pure in
  `src/features/chat/answering.ts`. Answer is disabled when the draft has nowhere to go — the first
  unanswered question refuses free text, or every question is already answered on the card, which is
  submitted from the card. An answer that is refused comes back like a message, its words with the
  reason over them in the draft of its conversation; refused from the card, it stays on the card,
  and the strip over the composer says why.
- **Uncertain delivery** is never resent automatically. Where the time ran out, the connection went
  first or the gateway failed for a reason that settles nothing (`DEFINITE_FAILURES` in
  `stores/chat.ts` lists those that do), nobody knows whether the message arrived. It stays in the
  transcript, words and all, and a strip over the composer says "Delivery unconfirmed" with Retry
  and Dismiss. Retry sends again all that the first send carried, under the same request id. That it
  cannot leave, or is refused, says nothing against the message having arrived the time before, so
  the message stays as it was, and a strip over the first says why. What settles it is an answer, or
  the device naming the message by its id, in an event or in its queue, whatever became of the
  answer (`forgetArrived` in `stores/outbox.ts`); the same words alone settle nothing, since they
  can have come from somewhere else. Dismiss gives the message up, and its bubble goes with it
  (`dismissSend` in `stores/chat.ts`).
- **The composer is gated on `control`**, never on `state`.
- **The field fits what it shows** (`src/features/chat/fieldFit.ts`). `fitField` sizes the
  composer's textarea to its words, and while it has none to its placeholder, up to eight lines,
  past which it scrolls inside: 176 px at the app's own text size, and at most two fifths of the
  window's height. It has a scroll bar only there, where it can grow no taller. A bar takes room on
  Windows, on Linux and beside a mouse on a Mac, so one that came sooner, for the instant the field
  is a line behind its words, would narrow them into a line more than the field was measured for,
  and so stay. As it comes, an end of the words that was in sight stays in sight. While they stand
  on one line the field is beside the controls; once they do not, or less than 160 px is left there
  (more with larger text), it takes a row of its own, which on a phone it always has. `useFieldFit`
  decides that from the room between the first button and whatever follows the field, which is the
  same column of the glass in both shapes, so the two cannot take turns. Browsers disagree on
  whether a placeholder counts in `scrollHeight`, and a field can be asked only about the width it
  has, less what a bar takes of it, so both are measured on the words of a twin textarea — the
  field's class, the width in question, `overflow: hidden` — put beside the field for the
  measurement and removed at once. The fit runs in a layout effect whenever the words or the
  placeholder change, and again when the glass or the controls beside the field change size: a
  `ResizeObserver` notices, and the fit runs on the next animation frame, because resizing the field
  inside the observer's own callback is a resize loop. `.composer-input` also has `min-width: 0`:
  the field may shrink below a textarea's twenty columns, so the controls beside it stay inside the
  composer at 320 px. A press beside the words is a press on the field: `ComposerField.tsx` wraps
  the textarea in a label that fills its cell, and keeps such a press from taking the focus away
  first, and a phone's keyboard with it. `tests/composer-placeholder.test.tsx` and
  `tests/composer-shape.test.tsx` drive it on a simulated layout.
- **A session's state is a ring round its agent's mark** — in the rows of both lists, in the
  conversation's title and on its last line. `sessionRing(session, online)` in
  `src/components/sessionRing.ts` is the rule (`docs/DESIGN.md` § "The ring round the mark"):
  `starting` and `running` work, `needs_approval` and `needs_input` wait, `error` failed, and so did
  a session at rest whose last turn did (`activity.kind` `failed`, A73); every other session, and
  every session of a device that is offline, has none. The working ring is an arc that turns once in
  two seconds, only by `transform`, so the compositor runs it and a list of running rows costs
  nothing in JavaScript; under `prefers-reduced-motion` it stands still, which still says that the
  session is at work, and so it does while the connection is lost. It turns by steps, thirty a
  second (`agentDisc.css`), and by the page's clock: the animation begins anew whenever its row is
  drawn again, so `MarkDisc.tsx` sets its start time, and all of them step in the same frames, the
  last line's half a step after the others. A frame that is late has both and draws them as one
  rectangle, so the lower fades of the list and of the transcript (`--fade-h`, 80 px) begin under
  it, 2 px below the last line at rest; `tests/useDockInset.test.tsx` holds them to that line's 18
  px over the composer. A row at work scrolled under the list's fade or its search still has the
  glass worked out anew as it turns. In the title, which is on glass, the ring is a pale whole
  circle that does not turn. In a row the disc is decoration, because the row's name says the state
  in words; in the title it says the agent and the state itself (`label`).
  `tests/sessionRing.test.ts` walks the rule and `tests/AgentDisc.test.tsx` reads the drawing.
- **A session's tone** is one of five: `dotTone(state, control, online)` in
  `src/components/dotTone.ts`, never the state alone, because a finished turn on a live session and
  a session whose CLI exited both report `idle`. The web draws the ring instead and asks for the
  tone in one place, where Close has to know whether the agent is at work (`useCloseSession.tsx`).
  The five tones and when each applies are the table in `docs/DESIGN.md` § "The tone of a session";
  `tests/dotTone.test.ts` walks all of it.
- **The dots that are left** are of a connection or a device, with their looks in
  `src/components/ui.css`. At the head of Settings the dot is green while the app's socket is up, an
  amber that pulses while it is coming up and grey while it is down (`connectionTone.ts`). In Add
  device a grey one pulses until the computer has connected and is green from then on. `OnlineDot`
  is a device's own, green while the device is online and a grey ring while it is not, and it never
  moves; that a device is updating itself is said by the ring round its laptop (§ "The device row").
  Under `prefers-reduced-motion` nothing pulses. `tests/dots.test.tsx` reads those rules and the
  class each dot renders.
- **`control: "shared"`** (amendments A10 and A11) is a live terminal session the device is
  attached to. It behaves like `remote`: the composer, the queue and approvals all work. What the
  attachment cannot carry is hidden rather than disabled, and "Take over" never appears, because
  there is nothing to take over. Three optional agent booleans say what it carries —
  `shared_interrupt`, `shared_settings` and `shared_attachments` — each defaulting to false.
- **Long output folds** beyond 20 lines, with "Show more (N lines)" under it. History arrives brief
  (A60, § "Opening a conversation"), and a live event has bounds of its own, so a step can hold only
  a part of its input, output or patch, or none; opening it fetches the block. A request that was
  cut is not opened but decided on, so its card says that it was cut and fetches the block at **Show
  everything** (`cards/CutNote.tsx`), a button that keeps its width while it says "Loading…".
- **A command's line ends between two words**, and inside a word only where that word alone is
  longer than the line: in a request's card and in an opened step (`components/WholeWords.tsx`), and
  where a sentence has a command in it, in the manual steps of pairing and over the field of a
  session its terminal holds (`components/WholeSentence.tsx`). A browser ends a line after a hyphen
  or a slash as readily as at a blank, and no stylesheet can ask it where it did. So `useWholeWords`
  asks the browser where it put each word (`cutWords.ts`), and a word that a line would end inside
  of gets an element of its own, with those after it on its line. A command that fits, or whose
  lines all end between two words, stays the one text it was. No text is added, so what is selected,
  copied and read out is the command, and the button that opens a folded one counts its lines as
  they stand. One of more than 16,384 characters breaks as the browser has it, because going through
  its words would hold up the page. In a sentence a line may also end beside a Chinese character or
  mark, since a clause without blanks would be one word. `tests/wholeWords.test.tsx` and
  `tests/attachHint.test.tsx` hold it.
- **No letter of a request is cut off at the side**, where nothing would say so (`cards.css`). A
  folded text is cut in its height alone, and the button under it counts the lines that are out of
  sight. A folded plan is as wide as its card, because it is cut and fades at its own edges. What a
  long line goes on in is set in with a padding, and an empty box takes the first line back to the
  edge (`.ask-line`). A negative `text-indent` looks the same, but with it WebKit ends the first line
  too late where a word is longer than the line, by up to the whole indent.
- **A change is a card for each of its files** (`blocks/changedFiles.ts`, `blocks/DiffView.tsx`).
  However many files a step or a request is about, the device sends one patch, one count and a title
  that names the first, "src/a.py +2 more" (`PROTOCOL.md` 5.5), which `lib/filesNamed.ts` takes
  apart so that the string tables can put it into words. `filePatches` (`blocks/patchLines.ts`)
  splits the patch wherever two names stand right over a hunk. Those names say that a file is new or
  goes, and its last line says where it is moved to; nothing is guessed from the lines between.
  Where a patch of several files was cut, the last of them has no count and says nothing of where it
  is moved to, since half a path is another place, and names that lost all their lines are left out.
  A device that does not name the files in the patch gets one card, with the whole path of the
  first, "and 2 more" and the count of them all. Each card is a `group` named by its head, and
  remembers for itself whether it is shown to its end (`openedSteps.ts`); a character that hides in
  a name is drawn as its code point (`cards/textRuns.ts`). A patch in the text of a reply stays
  one card, with the names of its later files among the lines. What a patch says of a file that has
  no line to draw is left out of a step and of a reply; `askedChange` hands it to the card of a
  request beside the files (`splitUndrawn`, `blocks/patchLines.ts`). `tests/changedFiles.test.ts`,
  `tests/DiffView.test.tsx` and the lists `files` and `asked` of `fixtures/interface/patches.json`
  hold all this.
- **An approval's card says or shows all that was asked for** (`cards/approvalAsk.ts`,
  `cards/unsaid.ts`). Each field of the request is said or drawn by the card, or laid out under the
  name its agent gave it (`AskFields.tsx`), or left to **Details**. A short fixed list is left
  there, the fields that make no difference to what will happen (`ASIDE`): `timeout`, which lines of
  a file are read, what the agent says beside its reason. So is the call of a shell that the command
  on the card was taken from. A field nobody here knows is laid out, and so is every argument of a
  server's tool. Four fields that make a command or a change more than it looks are put into words
  (`AskNotes.tsx`), `dangerouslyDisableSandbox`, `grantRoot`, `replace_all` and `run_in_background`,
  in whichever spelling their agent has; one that does not hold what it should is laid out as it
  came. The access Codex asks for is read part by part (`accessAsked.ts`), and with one part there
  are no words for, the whole of it is laid out instead. A path on the card, in its title, in full
  under it, in the access asked for, in a note or at its foot, ends its lines between two names, and
  inside one only where that name alone is longer than the line (`VisiblePath`, on
  `components/BreakablePath.tsx`). A device from before A73 sends the agent's reason only inside the
  input, so it is read there (`askReason.ts`), but never for a tool nobody here knows. A value has
  the room beside its name that it takes, and a long one 24 columns, a Chinese character counting
  two: on a phone a short one stays on its name's line and a long one goes under it.
  `tests/unsaid.test.ts`, `tests/accessAsked.test.ts`, `tests/approvalAsk.test.ts` and
  `tests/ApprovalCard.test.tsx` hold this.
  What it asks to change is part of that (`cards/changeToDecide.ts`): the whole path stands over the
  cards of the files where nothing else on the card has said it, a patch no file can be read from is
  shown as it came with its path and its counts, an empty new file has its path and `+0 −0`, and a
  character that hides in a line of a patch is drawn as its code point. Under the cards, in the block
  such a patch has, stands what the patch says of the files no card shows: git's whole heading of a
  file without a line, one that is only moved, copied, empty or given another mode; `Binary files …
  differ`; and `GIT binary patch` with all up to the next file. Of a file that has its card, only
  what that leaves out is listed under its `diff --git` line: another mode, a new file's mode if it
  is not `100644`, and the two names of one that is moved or copied. None of it is in a count.
  **Details** has the tool's name and its input with the same code points, and a button that copies
  the input as it came. `tests/RequestedChange.test.tsx` and `tests/ApprovalCard.test.tsx` hold this.
- **The shell around a command** is left out by two rules (`cards/shellCommand.ts`). Codex hands
  every command to one, `/bin/zsh -lc 'npm test'`. A request shows the command alone only where the
  shell is given exactly one word with nothing in it that it would still fill in, and an open quote
  is overlooked only where the device says that it cut the input; anything else is shown as it came.
  A step has run already, so its row and its details leave the shell out of a command that was cut
  as well, and of one without quotes, as a session the device only watches has them, `/bin/zsh -lc
  npm run typecheck`. A shell given that would run `npm` alone, so a request keeps it. The gateway
  reads its line of activity by the rules for a step (`gateway/rc_gateway/activity/shell_call.py`).
  `tests/shellCommand.test.ts` holds both.
- **For 700 ms after a card has closed no card takes a press** (`cards/pressApart.ts`). A settled
  request closes into a line, and the next card comes up under the pointer. The second half of a
  double click, or a second press because the device takes its time, would then decide on something
  nobody has read. The wait begins with the closing (`useClosing` in `cards/RequestCard.tsx`),
  whatever that card asked and whoever settled it, and not with the press, which can be seconds
  before. It holds for all that decides, the options of an approval or a plan, the words to a plan
  and a question's Submit, on a card that has only just come as well. What only opens something,
  Details for one, is free at any time. Until a card closes nothing has moved, so two that are both
  in sight can be decided on one right after the other, and "No, keep planning" and its Cancel can
  follow each other at once. A request that was settled before it was drawn starts no wait.
  `tests/cardPresses.test.tsx` holds it.
- **What floats over the transcript is taken off its edges.** The header and the dock with the
  composer lie over the scroller, which carries the two strips they cover as its padding and its
  `scroll-padding` (`frame.css`), so its first and last rows come clear of them and the browser
  brings a focused control into view between them. The dock's height is measured as it grows
  (`useDockInset.ts`, `--chat-bottom`). Whatever measures rows against the transcript's edges —
  where a conversation opens, what is on screen, whether the reader is at the end — takes the strips
  off first (`overlayInsets.ts`), and a reader at the end stays there when the dock grows.
- **Reading position** holds: the timeline auto-follows until you scroll away, then counts new rows
  behind a "Back to latest" button (`BackToLatest.tsx`), a disc of glass centred over the dock that
  widens into a capsule around that centre when it carries a count. One click goes down to the very
  end of the transcript, smoothly or, where the system asks for less motion, at once
  (`useReducedMotion`). The button leaves at the press and is not drawn on the way down
  (`useWayDown.ts`). That way ends where the end is on arrival, so what came meanwhile is not left
  under it, and the list sets out again when an older page that lands above has stopped the browser.
  The wheel turned up, a finger that drags, a key that goes up and the scroll bar stop the list
  where it is, and the button is back with its count. The page stops it itself, because Chromium
  carries on to the end whatever a hand does and Firefox only moves the end. A click, a tap and the
  wheel turned down stop nothing. Where something else takes the list away, as the focus can, the
  button is back two seconds after the list set out. What is followed is the height of what is drawn
  (`useScrollFollow.ts`), whether an event changed it or not: a longer last line, a notice, a card
  that folds, the row a step has while its computer is offline. What readers open themselves is left
  where it is: after a click in the transcript, and when the parts of a step or a request that its
  device left out arrive (A60), whether they are still at the end is read again before the new
  height is followed. `tests/useScrollFollow.test.tsx` holds this, and `tests/Timeline.test.tsx` the
  button and its count.
- **What is new is read off the rows as they are drawn** (`useMissedRows.ts`): it is the rows under
  the last one that holds a block the reader had when they left the end. So a step that joins the
  last row is not one more, rows behind an "N earlier steps" line count like any other, and a row
  that goes again, as that of a message the queue takes, is taken off. At Simple a row of steps
  counts once one of them has ended, so the row that a step under way has only while its computer is
  offline is none. Another level of detail starts the count again (`tests/missedRows.test.ts`).
- **"Back to latest" never lies over a request that waits for an answer.** While any part of a
  pending card's controls — an approval's buttons, a plan's choices or its feedback field, a
  question's options, its free-text field and Submit — is inside the transcript's visible area, it
  is not drawn, and once they have all left it comes back under the same rules, with the count of
  what arrived meanwhile, which goes on counting while it is hidden. Each card puts
  `usePendingControl`'s ref on those controls while its `status` is `pending`, and
  `usePendingControls` (`src/features/chat/pendingControls.ts`) watches them with an
  `IntersectionObserver` rooted at the timeline's scroller, less the strips the header and the dock
  cover, so what is on screen comes from layout and buttons under the composer are not on it; a
  sighting the observer queued for a control that has gone is dropped. An answered or expired card
  is not watched, and a browser without `IntersectionObserver` keeps the button to its other rules.
  `controlsOnScreen` and `showsBackToLatest` are pure (`tests/pendingControls.test.ts`), and
  `tests/back-to-latest-pending.test.tsx` drives the timeline with a fake observer. Where a
  conversation opens is § "Opening a conversation".
- **What the page has to say** about a conversation stands over its composer, a strip of glass each
  (`ChatNotices.tsx`, `DockNotice.tsx`): that the connection is lost, on top, because the dock grows
  upwards and what comes on top moves none of the others; a pending resume; why something that was
  asked for failed; and a message nobody confirmed. What the composer itself could not do is said
  inside its own glass, over the field (`ComposerNotices.tsx`, `useComposerErrors.ts`).
- **What failed is told in the conversation it was asked in, and nowhere else**
  (`useActionError.ts`). The page is one for all conversations and a refusal takes its time, so the
  person may be in another one by then, or on another page. Why something failed that the page
  itself asked for, a decision, an answer given on its card, a Stop, a takeover, a change of model,
  a removal from Up next, is kept with the conversation, beside its draft (`failures` in
  `stores/drafts.ts`), and is in the strip whenever that conversation is open. It goes when it is
  dismissed, when something else is asked for there, when it is over because there is a connection
  again or the computer is back, and when the request it was about is settled, in whichever app. A
  transcript that is still being read settles nothing by not having the request.
  `tests/action-error.test.tsx` holds it.

## Opening a conversation

Opening a conversation — from a list, a notification, a link, or another conversation in the
sidebar — is quick and lands where the person left off, not at the bottom of a long transcript
(`docs/DESIGN.md` § "Reading position").

- **One wait.** A conversation opened by its address, or read anew, is drawn before the list of
  sessions has come, and its rows come after that. From the one to the other the column has the same
  `Loading` in the same place (`awaited` of `ChatFrame.tsx`; § "Behaviour worth knowing", **Nothing
  is said of a list before it has come**), because a second one would be out of sight again for its
  first 400 ms. Until the list is here there is nothing else but, on a window without the sidebar,
  the way back where the header will have it (`header/ChatBack.tsx`). "This session is no longer
  available." is said only once it is here without the session (`NoConversation.tsx`).
- **Brief pages (A60).** Every `session.history` the transcript sends — the newest page, an older
  page, a hole or a resync being repaired — carries `brief: true` (`historyPage` in
  `src/stores/chat.ts`). A device that knows A60 cuts each `tool_call` in the page: `input` to 1 KiB
  with `input_truncated`, no `output` with `output_truncated`, no `diff.patch` with
  `patch_truncated`, the path and the counts kept. Such a step can be opened, and opening a finished
  one whose content was cut (`isCut` in `blocks/toolCut.ts`) fetches the whole block once with
  `session.block` (`blocks/useStepOpen.ts`). "Loading…" stands under what the step already holds
  while the block is fetched, and "Open full output", which asks again, stands there if the fetch
  failed (the strip over the composer says why). `replaceBlock` marks the item `full`, so the step
  asks nothing more; a later event for the block is a new copy without the mark. A running step is
  not fetched: its next event brings the output. A device from before A60 ignores the field and
  sends the page in full, which the rows draw as they always did.
- **The newest page goes out with the subscribe.** `useChat.open` no longer waits for the subscribe
  reply before it asks for the newest page: when none was read, the page is sent right after the
  subscribe, and the two are merged by block whichever answers first. The subscribe went out
  first, so the page holds everything up to the `last_seq` its reply carries, and once both are in,
  the timeline is counted as read through that count (`countAfterBoth`). `ChatSession.subscription`
  (`pending`, `live`, `failed`) says where this open's subscribe stands: `close` puts it back to
  `pending`, a page that reads well never clears the failure of a subscribe beside it, and Retry
  subscribes again even while such a page is still out.
- **A stale copy is a cold open.** The chat store keeps the three conversations left last. When the
  person opens one of them and the session's `last_seq` is more than 300 past the copy's cursor
  (`isStale` and `STALE_AFTER` in `chatSync.ts`), the copy is started again (`restart`) and read
  from the newest page, with no forward walk. `ChatPage` passes `{fresh: true}` when the route has
  moved to the conversation, and not when the socket came back, so a reconnect keeps the copy and
  the reader's place as before.
- **Where it opens.** `chooseAnchor` in `src/features/chat/anchor.ts` is the rule, pure. The
  person's own messages are `ownMessages`: a `user_message` whose `source` is not `agent`,
  delivered — not one the device holds back or one the CLI absorbed; an unconfirmed send is no row.
  A message of theirs numbered after the newest event the app held when the conversation was left
  means they wrote since, from a terminal or another device, and it opens on their newest message;
  otherwise it opens on their message nearest above where they were reading, the newest at or
  before that row; never read in this browser, on their newest; and with none of theirs to be
  found among the rows held, an older page is read first — at most two after the newest
  (`SEARCH_PAGES`, counted in `ChatSession.pagesAsked`, failures included) — before the tail.
  `useOpening` reads the timeline and the saved position into it once the rows are this open's (the
  subscribe answered and the newest page read), and `useOlderSearch` reads the older pages.
- **How it is placed.** `useScrollFollow` takes the opening: the row's top goes 12 px under the
  header, which lies over the transcript; when the rows from it to the end fit, or run over by no
  more than the 56 px that count as being at the end, the transcript sits at the very bottom and
  follows as before, because nothing would say that a last line lay under the composer; otherwise
  following is off and "Back to latest" carries the count as usual, giving way while a pending
  card's controls are on screen (§ "Behaviour worth knowing"). It places the opening again on every
  change to the rows and on a `ResizeObserver` callback — Markdown arriving lazily changes the
  height of rows above it — until the reader scrolls (a wheel, a swipe, the scroll keys, the scroll
  bar), touches or clicks the transcript, presses "Back to latest", or 2 s after it was first placed
  (`SETTLE_MS`). What was there when it was placed is not counted as missed. Older history pages in
  at the top only once the reader has scrolled themselves, so an opening near the top asks for
  nothing, and neither does a way down that sets out from there. Each row sits in a `.timeline-row`
  wrapper with `display: contents` that names its key and its `seq`.
- **One timeline per conversation.** `ChatPage` keys `<Timeline>` by the conversation, as it keys
  the header and the composer, so the follow state, the prepend anchor, the scroll and the opening
  start again when the route moves to another conversation instead of carrying over.
- **The reading position** is where the conversation was being read: the lowest row whose top is
  on screen (`lowestOnScreen`), by its place in display order — the `seq` of its block's first
  event, the key rows are ordered by, so a long row that finished late still sorts above a message
  drawn below it — with the timeline's `lastSeq`, the newest event the app held, beside it. `useReadingTracker` saves the pair at most once a second while the
  transcript scrolls, and when the conversation is left — another conversation, another page, the
  tab hidden, the page closing — so a reader who scrolled back into an older turn comes back to
  it. `readingPosition.ts` keeps it in local storage under `rc.reading.<username>`, beside the
  account's settings, one `[seq, held]` per conversation for the 500 read most recently. The page's
  origin is its gateway, so the browser already keeps it per gateway; it is never sent anywhere,
  and a browser that cannot store keeps it for the tab.
- `tests/anchor.test.ts` holds the rule, `tests/readingPosition.test.ts` the storage,
  `tests/useScrollFollow.test.tsx` the placement and the top-of-list wait, `tests/opening.test.tsx`
  the timeline's opening, its older-page search, the saved position and the keyed timeline,
  `tests/chat.test.ts` the brief requests, the page beside the subscribe and the stale copy,
  `tests/tool-brief.test.tsx` a step of a brief page and `tests/mock-brief.test.ts` the mock's
  pages.

## Shared terminal sessions

A session whose `control` is `shared` is driven by a live CLI the device is attached to, so the app
can inject prompts and answer permission prompts without killing the process. A Claude terminal is
attached through the channel shim; a bare `codex` TUI is attached through the shared app-server
daemon, which carries far more.

A control the attachment cannot drive is **hidden, not disabled with a reason**, and an attached
session carries no bar and no label of its own: it is driven like any other. Where a message goes is
what the empty field says, and only a session the terminal alone can drive is said to be "In use in
its terminal", in the field and nowhere else.

| Surface | Behaviour |
| --- | --- |
| Composer | Enabled, exactly as for `remote`, the round button and the queue included |
| Take over | Never shown. The device is already attached |
| Stop | There only when the agent lists the `interrupt` capability **and** the device reports `shared_interrupt`. A Claude channel reports it since A42, because the device types Escape into the terminal; where it is false the round button stays Send, and the "…" with Interrupt and send now is not drawn |
| Model / permission mode / effort | What the device can change opens its list or its card (`shared_settings`, A40); the rest is a word to read, as on a session a terminal holds, and one the device has not reported is not drawn. The title is a button wherever the device can rename the session (A55) |
| Attachments | Shown when the agent reports `shared_attachments`; otherwise the button and its file input are not rendered, and pasted files are ignored quietly |
| Attached bar | None. No page names the attachment |
| State | The ring, the row's second line and the status filter read a `shared` session exactly as a `remote` one |
| Approvals | Whatever `options` the block carries. A Claude relay sends Allow and Deny; the Codex daemon sends up to four decisions |
| Questions | Answerable, exactly as for `remote` (A20). Send is Answer while one is pending, and a question the terminal answered first reads "Answered in the terminal" |

The three booleans are independent and read straight off `AgentInfo`, so no surface needs
agent-specific logic:

| Agent | `attach` | `shared_interrupt` | `shared_settings` | `shared_attachments` |
| --- | --- | --- | --- | --- |
| Claude, through the channel shim | `channel` | true (A42) | true, `model` and `effort` only (A40) | true (A49) |
| Codex, through the app-server daemon | `daemon` | true | true | true |

Sending uses the protocol's own modes. On a running shared session `auto` steers when the agent
lists `steer` or reports `shared_steer` (A51: the device hands the message to a running Claude turn
at its next batch of tool calls) and is held otherwise, `queue` is always held, and `interrupt` ends
the terminal turn and starts a new one, so Interrupt and send now needs the same `shared_interrupt`
as Stop. The empty field says which of the two it will be: "Keep going, it reads this after the
current step" when the session can steer, "Keep going, this is sent when the turn ends" when it
cannot, by `canSteer` in `attach.ts`. `shared_steer` counts only on a `shared` session: one that the
device runs goes by `steer` alone, which Claude Code lists as well since A84.

Control changes arrive as a `meta` event carrying `control`, with a `status` event only when the
session state moves as well, so the app never infers the owner from a status change. The transitions
are `terminal → shared` when the attachment registers, `shared → terminal` when it drops, and
`shared → none` when the CLI exits.

### Approvals answered elsewhere

Both sides of a shared session see the same permission request, and whoever answers first wins. When
the terminal answered, the block resolves with the reserved decision `{option_id: "elsewhere", by:
"terminal"}`, which matches none of the offered options on purpose. The card closes into a line that
reads "Answered in the terminal", never the raw option id. Every other settled approval says how it
ended — "You allowed", "You refused", "Answered by a rule" — and names the option where that alone
does not tell which one it was (`cards/ending.ts`). What an option did is told by its id, from the
ids the devices and the agents are known to give, never by its `style` or its label: Codex's "Stop
the turn" and Grok Build's "Reject always" have the style of one more way to allow. An id nobody
here knows reads "You answered" with the option's name, under a dot in a ring.
`tests/requestEnding.test.ts` holds it.

### Questions answered elsewhere

A question an attached Claude Code session asks exists twice at the same moment: as the CLI's own
dialog in the terminal, and as a card here (A20). Either can answer it and the first one wins. The
card is answerable on a `shared` session exactly as on a driven one, and a question the terminal
answered first resolves with `by: "terminal"`, which the card reads as "Answered in the terminal" —
the same wording an approval answered there uses. The line it closes into says what was answered:
the options that were picked, or the free text that was typed, unless the question was `secret`. An
answer that arrives after the question ended is refused with `not_found`; it puts up no banner,
since the card already says how the question ended, while every other refusal of an answer is
reported as before (`tests/answer-refused.test.tsx`).

### A held message is a queue entry

A message sent into a shared session while its terminal turn is running is not a block at all (A19).
The device holds it, answers `accepted: "queued"`, and publishes a `queue` event naming it, so the
row from sending moves into "Up next" the way any queued message does. The `user_message` appears
only when the CLI takes it, with a `first_seq` after the output of the turn it waited for — where
the terminal draws it too. One `delivery` state is left under a bubble: "will be re-sent", for a
message the CLI read as mid-turn data. The device replaces the block under its original `block_id`
once the message lands, and the words go.

### A session its terminal holds

The disabled field says "In use in its terminal", whatever the agent is, and nothing else on the
page says it. The transcript's last line (`StatusLine.tsx`) tells what such a session is doing, as
of any other, and at rest there is none; only a screen reader is told there as well that the
terminal has it. **Take over** is in the composer alone, in the place of the microphone and the
round button, and follows the agent's `takeover` capability (`canTakeOver` in `composerState.ts`),
which Claude Code alone advertises. While the computer is offline nobody could take the session
over: the field says "This computer is offline" instead, the microphone and Send stand there greyed
out, and the line described below is not drawn. All of it is back with the computer.

Where the agent reports `attach`, one line in the composer's glass, over the field, says how to have
a session that takes messages from the terminal and from here (`attachHint` in `attach.ts`). With
`attach_ready` true it is `strings.compose.startAgain`, "Start Claude Code again in a new terminal
to write both there and here."; with `false` it is `setUpAndStart`, which has the command and the
computer's name before that, "Run rc-client shim install on mac-studio-office and start Claude Code
again in a new terminal to write both there and here." How the agent is started is `startHow`, by
the kind of attachment, because "start it again" is enough for pi alone:

| `attach` | The command | What the next start needs |
| --- | --- | --- |
| `channel` | `rc-client shim install` | "in a new terminal": a shell finds the shim only if it was opened after the shim came |
| `daemon` | `rc-client codex setup` | "without command-line options": with some of them Codex runs a server of its own, apart from the one the device joins |
| `extension` | `rc-client pi setup` | "in the terminal" |
| `leader` (A28) | `rc-client grok setup` | "without a sandbox": in one Grok Build refuses its leader |

There is no line where the device does not say whether it is ready, nor where there is a command to
run and no name yet for the computer to run it on. For a Claude Code signed in with an account on a
`team` or an `enterprise` plan the line goes on with `adminFirst`, "On a Team or Enterprise plan, an
admin has to turn on channels first.": until then nothing the shim passes on reaches the CLI,
however it was started, and the device cannot see whether it was done. What the line does not cover,
because nothing tells the web of it, is a Claude Code that is used through Amazon Bedrock, Google
Cloud or Microsoft Foundry and has no channels at all. `tests/attachHint.test.tsx` holds the
sentences, in both languages.

A shared Grok session needs nothing of its own: `shared_interrupt` shows Stop, `shared_settings` the
pickers, and `shared_attachments` the attachment button (A49).

### Settings the device can type (A40)

`shared_settings` used to be all or nothing, and for Claude it was nothing: the model and the
permission mode of a shared Claude session were A17 values. Since A40 the device types `/model`,
`/effort` and `/compact` into the pseudo-terminal its shim owns, and
`AgentInfo.shared_settings_keys` names what it can type — `["model", "effort"]` for Claude.
`canSetShared(agent, key)` in `src/features/chat/attach.ts` is therefore per key: absent keys mean
all four, `shared_settings` false means none. The composer draws each setting one way or the other —
the model card is live when any of model, effort or speed is settable and decides row by row inside;
the permission mode stays a word to read — so nothing beside the field fails when tapped. A change
on a shared session is drawn only once the device replies: the terminal has to confirm it, and the
reply's `Session` is what it now runs; `remote` sessions keep the optimistic drawing (A21). A
`conflict` from `session.set` or `session.command` is shown in the device's own words (`refusalText`
in `src/lib/errors.ts`), because only the device knows whether a turn was running or someone was
typing. The mock types too (`mock/typing.ts`): a change lands 1.5 s later, is refused with "the
terminal is busy; try again in a moment" while the session's scripted turn runs, and `/compact` is
listed, echoed and followed by a compaction notice.

### Stop on a shared Claude session (A42)

`canInterruptShared` needed no change: Claude's agent object now reports `shared_interrupt` (the
device types Escape into the pseudo-terminal, A42), so the composer of a shared Claude session has
Stop exactly as that of a shared Codex one. What changed is the refusal: a `conflict` from Stop —
"answer the prompt first" while an approval or a question is on screen — is shown over the composer
in the device's words through `refusalText`, because the canned sentence about taking the session
over names an action a shared session does not offer. The mock ends the scripted turn as
`interrupted`, refuses while its prompt is up and returns `{}` when idle (`mock/typing.ts`
`promptOnScreen`).

## Up next and editing a queued message (A43)

The ruling is `docs/DESIGN.md` § "Up next"; this is where it lives. The composer draws no queue
rows. `src/features/chat/UpNext.tsx` is one word beside the field, "Up next" with the number, the
first of them while anything waits (the number alone in a bar as narrow as the smallest phones',
§ "Layout and styling"), and its popover, titled Up next, lists the entries in the order they will
go: one line each with the full text in the tooltip, a paperclip and the
count for an entry with `attachments`, and an × that sends `session.queue_remove`. A `not_found`
there puts "That message has already been sent." in the strip over the composer — the sentence an
edit shows over the field, both from `queueRemoveText` in `src/lib/errors.ts` — never "Not found.".
Tapping a row edits it; an entry with files, a composer that cannot send (terminal-controlled,
device offline) and a field that is already editing one — one edit at a time — draw the row as plain
text, so only the × acts.

What waits stands in one place, the transcript or Up next, whatever comes first. The device's
`queue` snapshot says where, but the gateway lets the answer `queued` through while it holds the
session's events back, for up to ten seconds once a computer has come back (A56). So the answer
itself puts the message into Up next (`moveToQueue` in `src/stores/chatQueue.ts`): in front of the
others when it stops the turn, back at its `queue_ts` when it was edited, at the end otherwise. The
answer to `session.queue_remove` takes the entry out the same way (`dropFromQueue`), for the × as
for an edit; a second press before it comes asks for nothing more, and a refusal leaves the entry
where it is. The next snapshot replaces all of that. An attached session can draw a message before
the queue comes without it, so a `user_message` takes the entry of its id along (`takeFromQueue`);
only an `absorbed` one, which will be re-sent, stands in both. `tests/queued-answer.test.ts` covers
it, and `tests/queued-edit.test.tsx` the × and the edit on the page.

The edit is part of the session's draft (`src/stores/drafts.ts` `editing`: the entry's `ts`, its
original words, the draft set aside, and whether the words are on their way back), so it survives a
switch to another conversation like the words do. `src/features/chat/useQueuedEdit.ts` runs the two
round trips. It sends `session.queue_remove` first and begins the edit only when that succeeds: the
field's words and files go aside, the entry's words come in with the caret after them, and a
`not_found` answer instead puts "That message has already been sent." over the field. While editing,
a line over the field reads "Editing a queued message" with Cancel; the `/` panel does not open and
a pending question waits rather than taking the field. Send and Cancel, with the original words, are
`session.send {mode: "queue", queue_ts}` through `useChat.send`, even for an agent that could steer;
Interrupt and send now goes without `queue_ts`. The field keeps the words until the gateway answers,
with the round button's spinner and a read-only field that takes no files meanwhile, so nothing goes
twice: accepted or uncertain, the edit ends and the aside comes back, which holds Send for a moment
(`useSendGuard`); refused, the words stay, the edit goes on, and the error shows as for any send.
`queue_ts` is kept on the outbox entry, so a Retry of an uncertain put-back sends it again.

An entry can be a slash command, and an edit can make one of a message or a message of it (A85). It
goes back the same way whatever it has become, one with `anytime` included, and the name of one of
the app's own commands is a word like any other there. A command takes no files along, so those
attached during the edit stay in the field: the ones that are there when the answer comes join what
the aside brings back, as the files of a refused send do (`leavesFiles` in `useQueuedEdit.ts`). On a
device from before A85 an edit that names a command is refused while a turn runs, as below, and runs
it by `session.command` between turns.

## Walking through what was sent

The rules are `docs/DESIGN.md` § "The composer", **Up and Down walk through what was sent**, and the
cases are `fixtures/interface/input-history.json`. `src/stores/inputHistory.ts` is the pure part:
which messages of a transcript and its queue are inputs (`pastInputs`), whose key an arrow is
(`goesToHistory`), and the steps (`olderInput`, `newerInput`, `stepTo`). The walk is a part of the
draft (`walk` in `src/stores/drafts.ts`), so what was being written waits behind it in the store, and
everything that takes the field for something else ends it there: a send, a command or an answer that
left brings the waiting words back, and leaving the conversation, a refused send and the edit of a
queued message put a changed input behind them (`walkEnded`). Why a draft or a file of it came back
stays with it while the walk passes over it, until that is changed or sent.

The files of that draft wait with it. Those that are there when the walk begins (`filesBehind`) stay
where they are on the screen, and what is sent over the draft neither takes them nor waits for one
that is still being read. A file attached during the walk goes with what the field holds
(`filesThatGo`), as one attached to an edited message does, and is the draft's if nothing is sent. A
draft without a word does not wait (`waitingDraft`), so its files go with the input. They are kept
beside the walk and not in it, because the field takes every change of the walk for a step, and a
file that has been read meanwhile is none. `tests/walked-files.test.tsx` holds this.

`useInputHistory.ts` is the walk as the field drives it. Up and Down are the history's only on the
first and the last line as they are drawn, which a textarea does not tell: `caretLine.ts` measures it
in a twin of the field that exists only for the measurement. Behind the oldest input at hand
`olderInputs.ts` reads the conversation's older pages, ten at the most for one press, and the step is
then taken by itself, unless the person did anything else with the field meanwhile, sending included
and typing that comes back to the same words, or an input method, a dictation or an edit has the
field, or an Enter is about to send it. Such an input holds Send for a moment, as nobody has read it
yet, and so does a draft that is back after a send. While an unchanged input is shown neither the
list of commands nor a command's hint opens over it. Where the pointer is coarse the plus is a menu
(`PlusMenu.tsx`), and "Earlier messages" there opens the same inputs in a dialog
(`EarlierMessages.tsx`). `tests/input-history.test.tsx`, `tests/earlier-messages.test.tsx`,
`tests/caret-line.test.ts` and `tests/drafts.test.ts` hold it.

## Suggested replies (A83)

`useSuggestion.ts` asks `suggestion.get` for the conversation in front of the person once it has
waited for a message for 600 ms, and `src/stores/suggestions.ts` keeps the answer, a null one
included, under the transcript's last `seq`: each state of a transcript is asked for once, and a
request that failed may be asked again. A reply that is held keeps the language it came in when the
interface changes its own; the next one comes in the new language. The answers are kept in memory
alone and go at sign-out. `SuggestedReply.tsx` draws the words over the empty field where the
placeholder would be, two lines at most, with the key cap Tab behind them, or a button where the
pointer is coarse; Tab, or the right arrow without another key, writes them into the field as typing
does. The switch in Settings › General › Reading and the page before it (`SuggestionsRow.tsx`,
`SuggestionsConsent.tsx`) go by the rules of the task board's; both rows are
`AccountPermissionRow.tsx`. The mock (`mock/suggestions.ts`) has one reply, in either language: in
"Fix flaky auth test", after a turn that was allowed its command and had its question answered.

## Slash commands (A27, A80, A82, A85)

Typing `/` into the composer opens a list over the field: the app's own commands first, then those
the session's agent offers. An agent without the capability `commands` has the app's alone; Claude
Code has had it since A40, and offers more than `/compact` since A80.

**What the agent offers.** `src/stores/commands.ts` keeps one entry per `session_id`: the commands,
when they arrived, and whether a request is out. `ChatPage` calls `open()` when the conversation
opens and `refresh()` on the keystroke that opens the panel; `refresh` asks the device again only
when the last answer is older than `COMMANDS_TTL_MS` (60 s), was empty, or never came — the rule
`PROTOCOL.md` §6.3 states. A refusal is stored as an empty list rather than raised, and the stamp
keeps the next keystroke from asking again at once. Nothing is ever asked for an agent without the
capability, so the gateway never answers `unsupported` on our account.

**What the app has itself** (A82, `appCommands.ts`): `/resume`, `/new`, `/clear`, `/model`,
`/effort`, `/fast`, `/permissions` and `/rename`, each with the control it opens, and the names that
mean something only in a terminal. `useAppCommands.ts` says which of them this conversation has a
control for at the moment (`controlsOf`), by the same questions the control itself asks: a setting
the session cannot change, a rename the device cannot make or a computer that is offline leaves its
command out. It also runs them. The model card and the permission picker open through a handle of
the words beside the field (`PickersHandle` in `OptionPickers.tsx`), at the part the command names
and with the keyboard on it; `/rename` opens the header's dialog, or renames at once with a name
behind it, by the dialog's rules; `/new` and `/clear` open the new session page with this computer,
folder and agent chosen (`chooseLike` in `src/stores/start.ts`).

**Reading the draft** is `src/features/chat/commands.ts`, pure functions the panel, the send routing
and the tests all share, on every case of `fixtures/interface/app-commands.json`. What a slash may
name now is an `Offer`: the app's controls that can be used, and the agent's commands. `commandQuery`
is the partial name while the draft is a slash and nothing else — `/`, `/com`, `/skill:pdf` — and
null the moment a space follows, which is what closes the panel. `commandRows` gives the rows for it,
found by the start of a name or of an alias (A80) and without an agent's command that one of the
app's stands for. `commandNamed` reads a complete first word, a command's own name before another
one's alias. `commandSections` puts the rows under headings: the app's under the product's name, the
agent's under the groups the device sends, and an agent's without a group under the agent's name.
Without a command of the app's before them the ungrouped have no heading, nor has the only group of
an agent's, as it would say nothing. The device names the groups, so they stay English in Chinese.

**The panel** is `src/features/chat/CommandMenu.tsx`, with its keys in `useCommandPanel.ts` and its
own stylesheet. It is on the glass of a popover but is not one — nothing opened it, a keystroke did
— so it is drawn in the composer's own flow, over the glass and as wide as it, and never moves the
field. One row per command: `/name` in the monospace face, the description after it, the argument
placeholder at the trailing edge in a fainter grey. The argument is as wide as its words, and at most
half of what the name leaves of the line; the description has the rest, and each ends in an ellipsis
where it does not fit. Eight rows, or what is left of a low window, then it scrolls. The field keeps
focus throughout: the list is a `listbox` the field points at with `aria-controls` and
`aria-activedescendant`, and a mouse press on a row is `preventDefault`ed so the caret never leaves.
↑/↓ move the highlight and wrap, Tab and Enter take the highlighted row, Esc puts the panel away
until the next keystroke, and a click takes a row.
Taking a row writes `/name ` when the command takes an argument and `/name` when it does not, so the
second Enter runs it — the terminal's own second Enter. Once the first word is complete the panel
gives way to a one-line hint in the same place, naming the command and where its argument goes.

**Sending.** `useComposerSend.ts` asks `destinationOf` where the draft goes, one of four ways:

- **The app** opens the control. Nothing is sent and nothing enters the transcript, and a running
  turn does not matter. The field is left as after any send,
  the files staying in it. A name of more than 60 characters behind `/rename` is neither cut nor
  sent: the words stay, and the line over the field says the limit as the dialog does.
- **The device** gets `session.command {name, argument?}` through `useChat.runCommand`, by the name
  and never by an alias. `runCommand` mints the request id, puts the row in the timeline under it
  before the request leaves (A12, exactly as a message does), and marks it accepted when the gateway
  answers; a refusal takes the row away again and is said over the field, in the device's words, unless
  it is for a turn that has just begun (below). When no answer comes (`unanswered` in
  `src/stores/outbox.ts`), the command has run if the device's own row is there under that id, and is
  told as failed if it is not.
  One with `anytime`, such as `/status`, goes so during a turn too; what becomes of any other then is
  below, under **While a turn runs**.
- **A terminal** alone knows it, or the conversation has no control for that command of the app's:
  the words stay, and the line over the field says "/theme works only in the terminal." It stays
  until it is dismissed or the next thing is sent. With words behind the name it is a message.
- **A message** is everything else, which is how a terminal treats an unknown slash too.

**While a turn runs** `commandSend` says what becomes of a command without `anytime` (A85), on the
cases under `turns` in `fixtures/interface/app-commands.json`. Where the agent lists
`queue_commands` (`queuesCommands` in `composerState.ts`) it goes the way of a queued message, as the
line that was typed: `useChat.send` with `mode: "queue"`, behind a steering agent too, or with
`"interrupt"` from Interrupt and send now. So it has a message's row and Retry, stands in Up next and
is removed and edited there; one that stopped the turn stands there for a moment. It is in one place
at a time: its row goes when Up next has it, and the device's comes under the same id. A refusal is
told in the device's words all the same, as one of `session.command` is, behind a Retry and a Cancel
too (`agentLine.ts`): only the device knows what was in the way in a terminal. The files in the field
stay there, as they do for any command.
A turn can begin before the page hears of it. The device then refuses the `session.command` with
`conflict`, nothing of it has run, and where the agent lists the capability the line is sent once more,
into the queue. Only a refusal of that one comes back into the field. In an attached Claude Code, where
the device types the command into the terminal, every `conflict` does (`queuesRefused` in
`composerState.ts`): it is for whoever sits there, and comes too where the command may have run.
A message whose files are still on their way (A78) has its turn first as well, so a command sent behind
it goes the same way (`hasFilesOnTheWay` in `stores/outbox.ts`): its row stands under the message as
"Sending…", and it leaves for the queue once the message has left, or has come back into the field.
No row of the list dims, and the panel grows the footer "Runs when the turn ends" while one of them
would wait. Where the agent does not list it nothing is sent: the rows that would wait dim, the footer
is "Available when the turn finishes", and Send answers with that same sentence over the field rather
than spending a round trip on a `conflict` it can predict. `tests/queued-command.test.tsx` holds what
leaves for the device, and `tests/CommandMenu.test.tsx` what the list says.

**The output.** What a terminal would have printed comes back as a `tool_call` block whose `tool`
and `title` are the command itself. It is not one of the agent's steps (`isCommandOutput` in
`src/stores/timeline.ts`) but the answer to what the person asked for, so it has a line of its own
at Simple as at Detailed, never gathered with the steps around it: `blocks/CommandRow.tsx` draws
`/usage` once, the summary behind it, and the output when it is opened. A `compact` reports as a
`notice`; a Grok command may answer nothing at all, and the composer never waits for output.

**The mock** answers `session.commands` from `commandsFor()` in `mock/fixtures.ts`, and
`commandScript()` in `mock/script.ts` plays the echo and a plausible outcome: a `notice` for
`/compact`, a `tool_call` block for the commands that print, a short turn for the rest, and nothing
but the echo for Grok's `/context`, which renders in its own pager. Claude Code's list and what its
`/status` and `/skills` print are the protocol's examples word for word (`mock/claudeCommands.ts`,
held to them by `tests/mock-claude-commands.test.ts`), so its `/status` names a model and a folder
that are not the session's. The two run during a turn as well, without touching the turn, its queue
or a scheduled resume; any other command is refused with `conflict` then. Sent by `session.send`, a
command's line (`mock/commandLine.ts`) waits in the queue instead, and comes to the same outcome at
its turn: every agent of the mock that has commands lists `queue_commands` (A85). With
`mode: "interrupt"` it stops the turn and is answered `queued` as well, but goes in front of whatever
waits. The attached Claude terminal has it typed at once then, answers `sent`, and refuses it where it
refuses Stop, with "answer the prompt first" while a card is up. Words behind a command that takes
none are refused with `bad_request` where the device knows as much: of the two that run at any time
and of Claude Code's either way, and of Codex's in a `session.send`, while its `session.command`
leaves them out. `tests/mock-queued-commands.test.ts` loads the server itself, without a port, and
holds what it answers and what a session goes on with. The mock's Claude Code lists no `steer`: it
stands for a version from before A51's, so that a message waits in Up next there as well.

## Past sessions behind /resume (A81)

`/resume` stands in the list where the agent has `past_sessions` and the computer is online. Taking
its row writes `/resume `, and from there on the panel's place has the agent's sessions on that
computer (`PastSessionList.tsx`). What follows the blank is what is looked for. `pastSessions.ts` is
the part without a page, a store for each conversation's field (`pastSessionsFor`): the words a draft
asks for (`pastQuery`), the 250 ms the typing has to pause, the pages of `device.sessions`, an answer
to other words dropped, the conversation itself left out, and the next page asked for at once where
one brought too few rows to scroll. `usePastSessions.ts` is the list as the field drives it: the
marked row, Esc, which puts it away until the words change, and the rule that the arrows go round the
ends only once every row is there. Tab is not the list's. An Enter that is still held from taking
`/resume` chooses nothing, nor does one before the rows are those of the words in the field; where
they could not be read it asks again, as Try again does. Send does what Enter does, and brings a list
back that Esc put away.

A session that is in the list and not archived is opened as from the sidebar. Any other is brought in
with `session.open` first, and the row has the spinner until the reply is there. Only then is the
field left, as after any command of the app's, and the page goes to the conversation; whoever has
changed the words, pressed Esc or left meanwhile stays where they are. One that cannot be opened is
said over the field and the list stays. Nothing holds a session that was brought in until somebody
writes to it, so its row is in the computer's Archive until then. No agent hears of any of this.

The mock has 34 past sessions of Claude Code and four of Codex on the Mac beside those in the list
(`mock/pastSessions.ts`), 30 to a page, one without a title, and answers after 300 ms; a session it
brings in has a history of four messages. Its other agents have the capability too and nothing
beside what is in the list. `tests/past-sessions.test.ts` holds the store on a clock of its own,
`tests/PastSessionList.test.tsx` the list and its keys, and `tests/past-session-fixtures.test.ts`
the frames.

## A device row opens a terminal (A38)

Clicking a device row opens `/devices/:deviceId/terminal` when the device is online and
`Device.terminal` is true; otherwise the row stays put and says why in place ("This device is
offline." / "This device does not offer a terminal."), in amber for four seconds. The row's menu
reads Rename · Retry update (only while failed) · Show quota · Revoke, and Show quota is the link to
the device page (`docs/DESIGN.md` § "A device has a page, and a device row opens a terminal").

`features/devices/TerminalPage.tsx` is the screen, with `terminal.css`: at its head what a
conversation has — the way back on a disc, a capsule with the laptop, the device's name and under it
the status line (Connecting / Connected / Disconnected with Reconnect / Shell exited with New
shell), and a capsule with the voice assistant's button and **Close** — and xterm.js on a light
sheet filling the rest. The three stand in the page's flow, because nothing scrolls under them. A
device that is offline or offers no shell, reached by a link somebody kept, says so in the middle of
the sheet and is asked for nothing. The page is loaded lazily from `App.tsx` so the 336 KB emulator
stays out of the main bundle. `useTerminal.ts` joins the emulator to the session: on mount it fits
the terminal to its container and sends `terminal.open {cols, rows}`; `terminal.output` frames for
this terminal are base64-decoded (`lib/base64.ts`) and written, with `seq` watched for a gap;
keystrokes go out as `terminal.input`; a container resize is debounced into `terminal.resize`; a
lost socket shows Disconnected and, on reconnect, `terminal.attach` with the `terminal_id`
remembered per device in `sessionStorage` (`stores/terminal.ts`, cleared on sign-out), the
`scrollback` written before output resumes; `terminal.exited` shows the code and offers New shell;
Close, back or any route change sends `terminal.close`. Once a shell is connected the emulator takes
the focus, where the pointer is not coarse and nothing else on the page has it, so the first key is
typed into the shell. Every key is the shell's from then on, Tab among them, but **Ctrl+F11**
(`useWayOut.ts`): it goes from the shell to the page's first control, and from anywhere else on the
page back into the shell, and is never sent. The emulator's accessible description says so. It is
not Ctrl+F6, because macOS keeps Ctrl with F2 to F8 for its own keyboard navigation.
`terminalTheme.ts` is the light ANSI palette in the app's ink. `stores/connection.ts` dispatches the
two push frames to the store. Packages: `@xterm/xterm` 6.0.0 and `@xterm/addon-fit` 0.11.0, pinned.
The mock's `mock/shell.ts` is a fake shell — prompt, echo, `exit`, a 64 KiB ring, 16 ms coalescing,
rising `seq` — and `mock/server.ts` answers the five requests and detaches after a lost socket, so
the page can be driven; `dev-mac` offers a terminal in the fixtures and `dev-ci` does not.
`tests/DevicesPage.test.tsx` and `tests/TerminalPage.test.tsx` cover the row's tap rule and menu
order, open with the fitted size, output written, input and resize sent, attach after a reconnect
with the scrollback first, close on unmount, and exited with New shell.

## The new session page

`/sessions/new` is `NewSessionPage.tsx` in `features/sessions/start/` (`docs/DESIGN.md` § "The new
session page"): the chat sidebar with no row selected and, beside it, one centred block that begins
at 29 % of the window's height however much it holds (14 % at 640 px and narrower), 680 px wide
under a sentence that may take a conversation's whole column. Every way to a new session leads here:
the Sessions page's button, and the sidebar's, which adds `?device=<id>` for the computer of the
conversation it stands beside and on this page puts the caret back in the field. The address always
names the computer that is chosen, so a reload opens the page the same way, and so does signing in
for whoever opened the address signed out (`tests/App.test.tsx`).

- **What is chosen** is in `stores/start.ts`, in memory: the computer, the agent, what was chosen
  over that agent's defaults, the folder and whether it was typed, and the worktree. The words and
  the files are the draft `new` of `useDrafts` (`NEW_SESSION`), beside the conversations' own. Both
  wait while the person is elsewhere; a page left with nothing written, and no dictated words on
  their way to it, forgets the choices, and a sign-out empties both.
- **The computer** (`useStartDevice.ts`) is the one chosen, else the address's while it is online,
  else the first by name that is. Once settled it stays, also when it goes offline: nothing can
  start then, and a line in the box says "<name> is offline". `DeviceChoice.tsx` lists the ones
  online with their latency. Another computer takes the options back to its defaults and drops a
  folder that was picked, not one that was typed. With none online `NoComputer.tsx` offers Add
  device.
- **The folder** (`useStartFolder.ts`) is the one chosen, else the last one used on the computer,
  else its home, from `device.dirs` with no path. `FolderChoice.tsx` is its panel: the path in a
  field, where what is typed counts at once and Enter closes the panel, the eight folders used last,
  and **Choose another folder…**, which opens the folder dialog (below). `useDirectoryProbe.ts` asks
  `device.dirs` and `device.git` 400 ms after the last change; only a `not_found` is "This folder
  does not exist", and an answer that did not come says nothing. In the sentence `usePathFit.ts`
  writes the longest form of the path that fits (`pathForms.ts`: whole folders give way, from the
  one above the last upwards), and marks the sentence `data-tight`, which puts it on two lines,
  where not even the shortest does. Under the box `RecentFolders.tsx` lists the three used last, and
  cuts all of the path beside a name before a letter of the name, and `FolderState.tsx` says the
  branch whole, on more lines where one is too narrow for it.
- **The agent** (`startAgent.ts`) is the one picked, else the computer's first that is installed,
  and the picked one is there again on a computer that has it. `AgentPills.tsx` is a radio group;
  one that is not installed cannot be chosen, and says "not installed here" in its tooltip, or on
  the pill where nothing hovers. The permission mode and the model are the conversation's
  `OptionPickers`, opening downwards, over the agent's own defaults.
- **The box** (`StartBox.tsx`) is the conversation's: its `ComposerBox` and `ComposerField`, its
  files, pasted ones included, its guard for an input method's Enter, and its microphone. Enter
  starts and Shift with Enter breaks the line; Command or Control with Enter asks the box for the
  same from anywhere on the page but an open panel; a key held down starts nothing. Nothing starts
  either while a file is still being read, or for 700 ms after words that came into the field by
  themselves (`useSendGuard`). There is no command menu on this page.
- **Dictation** is the conversation's too (`useComposerVoice`, § "Voice"), on the draft `new`, with
  the same permission and waveform; polish is given no messages here, since there are
  none before this one. While it listens, or its words are on their way, nothing starts, and here
  that holds for words the person has typed over as well (A57, `waitsForEveryWord`), because the
  draft goes with the start; Cancel ends the wait. The microphone cannot be pressed while a start is
  out. Leaving the page closes it and lets the words land in the draft, and a sign-out closes it and
  drops them.
- **A start** (`startSession.ts`) takes the one place a start has and sends `session.create` once, without `first_message`. Nothing repeats that request, because
  the device does not recognise the same one twice. Its answer puts the session in the list and the
  first message goes the conversation's own way (`useChat.send`), so the conversation shows it at
  once and offers Retry when its delivery is uncertain; one refused for sure is a draft again, in
  that session, with the reason. The conversation replaces the page in the history. All of this runs
  outside the page, so a start goes on when the person looks elsewhere, and then moves nobody. Words
  too long for a message are refused before anything is asked.
- **When it is refused**, everything stays on the page and the box says why, in the computer's own
  sentence where it sent one, until something else is chosen, typed or added there or the next start
  goes out. **When no answer comes** — the time ran out, or the connection went with the request out
  — `findStarted.ts` reads the list, eight times at most and two seconds apart, for the one session
  the request can have made: new since then, on that computer, with that agent, started from an app,
  in that folder or in a worktree under its repository. One found, once it has stopped starting, is
  opened with the words as its draft ("The computer did not confirm in time, so this has not been
  sent yet."), because it is a guess, and nothing is sent to a guess. With none, or more than one,
  or the person elsewhere, the words stay on the page: "No answer from the computer. The session may
  already be in the list."

`tests/new-session-page.test.tsx` holds the page, `tests/new-session-folder.test.tsx` the folder and
the worktree, `tests/start-sentence.test.tsx` what the sentence says at each width,
`tests/start-dictation.test.tsx` the microphone, `tests/files-being-read.test.tsx` the files a start
waits for, and `tests/start-session.test.ts` the start with every way it can go wrong, a sign-out in
the middle included.

## The folder dialog (A37)

`features/sessions/DirectoryPicker.tsx` is the modal that **Choose another folder…** opens on the
new session page, "Choose a folder" (选择文件夹): the path, broken only between two names, after a "/"
or on Windows a "\", where it takes more than one line (`components/BreakablePath.tsx`), Up one
level, the folders inside with a branch mark on repositories, or "No folders in here", Cancel and
**Use this folder**. It begins with the folder in the page's sentence, or with the computer's home
where that folder is known not to be there.

**Reading a folder** is `useFolderListing.ts`: `device.dirs`, for one folder at a time, which
changes nothing on the computer. The folder on screen stays until the next one has been read, and of
several pressed in a row it is the last that opens, whichever is answered first. Where one could not
be read the dialog says why. A folder the computer refuses is named, by the last part of its path or
"~" for the home folder, because the path on screen can be another's: "SideCode is not allowed to
read “Documents”. Allow it on the computer, then try again." (`forbidden`), "“Documents” is no
longer there." (`not_found`). Anything else is said as anywhere in the app (`errorText`). With a
list on screen the reason stands between the path and the list, which can still be used, until
another folder has been read.

With no list yet, the path is that of the folder asked for last, and the reason stands under it with
**Retry**, which asks for that folder again. Beside it is **Open home folder** (打开主文件夹) where the
computer refuses that very folder, since Retry alone would lead no further. After a timeout, without
a connection or with the computer offline, home could be read no better, and where home itself is
refused nothing else is left to open: there Retry stands alone. A folder asked for without a
connection, or whose answer was lost with one, is not given up: the reason is "No connection right
now. Try again once it is back.", and the folder is read by itself as soon as there is one again.

**New folder** sits beside the path (`docs/DESIGN.md` § "The three screens"). Pressing it gives up a
folder that is still to be read, so that none takes the one on screen from under the name being
typed, and reveals `NewFolderRow.tsx`: one mono field (placeholder Folder name, autofocus, Enter
creates, Escape cancels the row and not the modal), Create and Cancel. Create sends
`device.mkdir {device_id, path: <the listing on screen>, name}`; the reply is a `DirsResult` of the
new, empty directory and becomes the listing on screen, so **Use this folder** picks it and the
page's sentence names it. A `conflict` shows "A folder with that name already exists." under the
field and keeps the name for editing, and a `forbidden` "SideCode is not allowed to make a folder
here." Every other refusal is said the same way, in the app's words for its code where there are any
and else in the device's own, as for a slash or a leading dot (`bad_request`). The reason stays
until something is pressed, but for the one that there is no connection, which goes once there is
one. Nothing is made by itself then: the person presses Create again. The row owns no request and no
state beyond its text, so a clash never loses what was typed.

The mock's directory tree is `mock/dirs.ts`, so that its `device.mkdir` can make, clash and refuse
like the device. `tests/folder-listing.test.tsx` holds the reading, `tests/DirectoryPicker.test.tsx`
the row and `tests/mock-dirs.test.ts` the tree.

## The session row

A session in a list is `features/sessions/SessionLine.tsx`, two lines beside its agent's mark
(`docs/DESIGN.md` § "The session row"): the title, the project and the time, then what the session
is doing or last said. `activityLine.ts` words that second line from the summary alone,
`Session.activity` (A73) with the state, the pause and the turn's start, so the list never opens a
conversation to describe one. A step is a verb of ours and what it acts on, "Editing retry.py", or
the first of several files and how many more there are, "Reading a.py and 2 more"
(`lib/filesNamed.ts`), and a command the agent described (`described`) is its own sentence, "Run the
auth tests"; against a gateway older than A73 a running session says "Working · 4m". The row is a
memo, and so is `SessionItem.tsx` around it, which reads its own session and nobody else's: a turn
at work redraws one row, and an update that moves none goes through no other. The row's height is a
floor, `--row-h`, with the lines in em. Its accessible name is written out, title, state, project,
agent and time, so what changes every two seconds is never read aloud.

The chat sidebar and the Sessions page are the same list, `SessionGroups.tsx`: each device's header,
its rows and its Archive. The page asks for it `full`, which gives a row two things the sidebar has
no room for. The working directory (`tildePath`) stands at the end of the second line, in
`.session-item-path`, and is cut at its head: `direction: rtl` on the span puts the ellipsis at the
start, and a `<bdi>` around the text keeps the characters in order. It is also the row's tooltip,
which is all that is left of it at 760 px and narrower. And `SessionCloseButton.tsx`, a cross,
stands beside the row's own button, before More, on a session that can be closed (`offersClose`).

A list of more than 60 rows, active ones or an Archive, does not have them all in the page
(`SessionRows.tsx`). It has those near what is in sight, ten or more on either side, the first and
the last, and gaps as tall as the others, so it is as long as with all of them and an Archive of
hundreds opens as quickly as one of thirty. `rowsInSight.ts` counts them from where the drawn rows
stand and not by a height of its own, so larger text needs nothing more. `useRowsInSight.ts` looks
at the page when what scrolls the list has scrolled, the window or the list has another size, the
sessions have changed or the keyboard comes to a row; rows come and go by tens, so most looks change
nothing. It looks after a scroll in an animation frame that the scroll event asks for, which is still
the frame that shows the new place: once a page was laid out inside a scroll event, Safari 27.0 holds
nothing of it in place any more. A row stays wherever the list is scrolled while the focus is in it,
or was last, and while its menu or the question of its Close is open or a Close is on its way
(`data-held`), and so do the two beside it, where Tab goes next. Every row says which of how many it
is (`aria-posinset`, `aria-setsize`). The browser's own search in the page finds only the rows that
are drawn, and the list's search finds all of them.

While the rows of such a list are at the upper edge, `HoldPlace.tsx` keeps what is in sight where it
is when sessions come, go or change places: the page goes as far as most of the heads and rows in
sight have moved. Browsers hold on to the one line at the upper edge, or to nothing. Where a session
was closed, what stands over it stays and the next one comes up into its place; at a fold the head
that was pressed stays.

A row has one menu in either list (`useSessionMenu.tsx`), from its More, a right-click or the menu
key: Rename (§ "Renaming a session (A55)") and, under a rule, Close session, which does what the
cross does, through the one `useCloseSession` of the row. With neither to offer the row has no More,
and the browser keeps its own menu. More and the cross lie over the time and are drawn while the
pointer or the keyboard is on the row, or its menu is open.

Where nothing hovers (`hover: none` at the end of `sessionLine.css`) no row draws the cross, and
More stands beside the time with 44 px to hit: on every row of a `full` list, as pale as the time,
and in the sidebar on the selected row alone. The menu of the others is what a browser sends a
`contextmenu` for, a long press where it does, and their conversation's "…" has both as well.

`tests/session-line.test.tsx` holds the row and `tests/activityLine.test.ts` the words,
`tests/session-row-menu.test.tsx` the menu in both lists and what of it a touch screen draws,
`tests/SessionsPage.test.tsx` the page with its path and its Close, `tests/Sidebar.test.tsx` the
sidebar without them, and `tests/unseen-dot.test.tsx` the dot of a result nobody has opened, in
both. `tests/rowsInSight.test.ts` holds the rule of the long lists, `tests/session-rows.test.tsx`
what such a list draws in both places, `tests/session-rows-place.test.tsx` that what is in sight
stays where it is, and `tests/session-rows-held.test.tsx` the keyboard in it and the rows that stay
drawn; jsdom lays nothing out, so `tests/listLayout.ts` does.

The conversation says the same of its session in the capsule at the middle of its header
(`chat/header/ChatTitle.tsx`): the mark in its ring, the title, and under it `project · branch`, the
branch only where there is one. Each line is cut short at its end where the capsule, 560 px at most,
has no more room, and the pointer resting on the title says all of it. The computer, with "offline"
after its name while it is, and the whole path are at the head of the "…" menu
(`header/SessionFacts.tsx`), the path on as many lines as it takes, broken only between two names.
`tests/ChatHeader.test.tsx` holds the title, the line under it and the mark.

## Filtering by status

Over the Sessions page's list the search and three filters are one line (`SessionsToolbar.tsx`): the
search (`SessionSearch.tsx`, the sidebar's as well), then the status, the agent and the device
(`SessionFilters.tsx`). The capsule under them, flat glass because it scrolls with the page, is an
element of its own, `.sessions-capsule`, so that at 640 px and narrower the search has it to itself
and the filters stand on a line under it. Each filter is a `FilterWord.tsx`: a `Popover` whose
trigger is the word it is set to, quiet until it narrows the list (`.chosen`), and whose panel is a
`listbox` that takes the focus on the row in use and hands it back to the word with the choice.

The status filter offers **All states**, **Running**, **Waiting** and **Ended** (全部状态, 正在运行,
正在等待, 已结束). It is always drawn, named "Filter by status, Waiting" for a screen reader — the
filter, then the word — and its chosen row is marked, All states included. The rule is
`matchesStatus` in `src/components/statusFilter.ts`, and it goes by the ring the row draws,
`sessionRing(session, online)`, so that what one picks is what one sees. The three options that
narrow the list share the four rings between them: every session is in exactly one.

| Option | Ring | What the session reports |
| --- | --- | --- |
| All states | every ring | everything |
| Running | `working` | `starting` or `running` |
| Waiting | `waiting` | `needs_approval` or `needs_input` |
| Ended | `none` and `failed` | everything else: `idle`, `readonly`, `stopped`, `error`; and any state on an offline or unlisted device |

Who holds the session does not matter: one that finished its turn is Ended here while its CLI is
still open (`docs/DESIGN.md` § "Session lists: by device, then by activity"). Ended holds a
session on a device that is offline, or that the gateway no longer lists, whatever it last reported.
A session on a device the gateway never listed counts as offline, as its group's header says. A
state this build has never heard of — a newer device can report one — has no ring, so it is Ended
and the three options leave no gap.

- **It combines with the other filters.** `selectSessionLayout` applies it before the grouping,
  beside the device filter, the agent filter and the search, each narrowing what the last left, so
  a device whose sessions all drop out is not drawn. It lives in the sessions store as
  `statusFilter` — in memory, like `agentFilter` — and the chat sidebar leaves it alone
  (§ "Behaviour worth knowing"). Signing out already puts it back: the store's `reset()`, which
  sign-out calls, sets `agentFilter` to none and `statusFilter` to All states beside emptying the
  list, and the search text and the device filter are the page's own state, which goes with the page.
- **It shows what it found, as a search does.** While a status narrows the list, a device the reader
  folded is open and an Archive that holds a match is open, without touching `collapsedDevices` or
  `archiveExpanded`; choosing All states hands both back. Ended would otherwise show nothing but
  closed Archives, which is where most ended sessions live. Under a status, as under a search, the
  headers of those groups are inert (`aria-disabled="true"`, no pointer, no hover ink): a click on
  one would change nothing on screen and would only flip the stored fold.
- **The empty list says why** (`useEmptyWords.ts`, for both lists). A search is answered first:
  "Nothing matches that search." and "Try another word, or clear the search." Then an agent or a
  device filter, with a status or without, since no one of them can be blamed for the pair: "No
  session matches these filters." and "Clear a filter to see more sessions." (没有符合这些筛选条件的会话。 /
  清除一个筛选条件即可查看更多会话。) Then a status alone: "Nothing matches that status." and "Choose All states to
  see every session." With nothing narrowed there is nothing yet, and the page says where a first
  session comes from or, while no computer is paired, a first computer. The filters are drawn in all
  of them, so the way back is one choice away. The sidebar, whose search is in sight, says the first
  sentence alone where the list was narrowed. Neither says anything until the sessions and the
  computers have been read.
- `tests/statusFilter.test.ts` holds the rule and the partition, an unknown state included,
  `tests/sessionLayout.test.ts` the selector with a status and the `revealing` flag,
  `tests/SessionsPage.test.tsx` the menu, the narrowing, the reveal, the inert headers, the empty
  wording and the store, `tests/GroupHeader.test.tsx` the locked header and its stylesheet, and
  `tests/Sidebar.test.tsx` the sidebar that does not apply the status, says when one agent narrows
  it, and whose own search locks its headers.

## Renaming a session (A55)

A session's name is the agent's. `useSessions.rename` sends `session.set` with `title` alone and
resolves with the session the device answers with, whose title is what the agent now holds: the
device normalises the name, and Claude Code suffixes one that another live session has. Nothing is
drawn ahead of the reply, and the reply's title is what the row, the sidebar and the header show,
with no "Saved as" notice. The reply keeps `updated_at`, so a renamed row keeps its place.

- **When it is offered.** `canRename(agent, online)` in `features/sessions/rename.ts`: the session's
  agent on its device lists `rename` and the device is online — the capability, never a version.
  Terminal-held rows and rows in the Archive are offered it like any other. A device from before A55
  lists nothing, and the app then draws no new control at all.
- **Where.** The conversation's title is a button (`.chat-title-btn`, tooltip "Rename"), pressed
  anywhere on its capsule, only while it is offered, plain text otherwise; the header's "…" has
  Rename under the same condition. A right-click on a session's row in either list, the
  ContextMenu key or Shift+F10 on the focused one, or the row's More button opens the row's menu,
  where Rename is first (`components/ContextMenu.tsx`, `useContextMenu.ts`,
  `features/sessions/useSessionMenu.tsx`; § "The session row"): the first item has focus, the arrow
  keys move, and Escape, Tab, a press outside, a scroll or a resize closes it. The Sessions page,
  the sidebar and the header own the dialog's state, so a row that moves between lists, as one does
  when its CLI exits, does not take an open dialog with it.
- **The dialog** (`SessionRenameDialog.tsx`) is the device rename's dialog with one field, "Session
  name", prefilled and selected. The name is the text trimmed as the device trims it — a text of
  nothing but space, control and zero-width characters (U+200B, U+FEFF, U+0085) holds none, while
  the U+200C and U+200D that join an emoji sequence stay — and it is kept to 60 code points, counted
  as `[...s].length`, the way `maxLength` would: an edit that would grow it past that is cut there
  (`keepToLimit`), an input method's composition when it is committed and not while it is composed,
  and "Names can be up to 60 characters." says why. A longer name the agent already holds is shown
  whole, with that line and Save disabled until it is shortened. Save is also disabled while the
  trimmed text is empty ("Enter a name.") or unchanged. Enter saves, except an input method's Enter;
  Escape and Cancel close it, except an Escape that cancels a composition. Save shows a spinner and
  locks the field while the device answers, which a typed Claude rename takes up to about 8 s to do,
  and focus stays in the field. A refusal stays under the field with the dialog open, and goes when
  the name is edited: `conflict` is "The session is busy. Try again later.", `unsupported` is "This
  session can't be renamed from here. Rename it in its terminal.", and every other code keeps the
  app's own words (offline, timeout, the device's sentence, the generic line). Both languages are
  in `strings*.ts`.
- `tests/session-rename.test.ts` holds the rules and the store, `tests/SessionRenameDialog.test.tsx`
  the dialog, `tests/session-rename-entries.test.tsx` the entries and when each is offered,
  `tests/ContextMenu.test.tsx` the menu, `tests/mock-rename.test.ts` the mock device and
  `tests/protocol-fixtures.test.ts` the contract's frames.

## Closing a session a terminal holds (A61)

A row a terminal holds — `control` `terminal` or `shared`, not archived — offers the same Close as
a row the device drives (A39) when its agent lists `close_terminal` on its device and the device is
online (`offersClose` and `canCloseTerminal` in `features/sessions/close.ts`); the capability is
the only question, never a version, and the request is A39's `session.archive {archived: true}`.
On the web both are wherever Close is (`useCloseSession.tsx`, beside it): in a row's menu in either
list, on the Sessions page's row and last in a conversation's "…".

- **It always asks.** `closeQuestion` gives the dialog's paragraphs: "This also quits {agent} in its
  terminal on {device}. Anything typed there and not sent is lost." (随码: "{agent} 在 {device}
  终端里的进程也会退出，终端里尚未发送的内容会丢失。"), with the agent's name as the app draws it and
  the device's as the gateway reports it, and A39's "The agent is still working; what it has not
  finished is lost." after it while the agent works. The title is "Close this session?" and the
  buttons Close and Cancel. A session the device drives still asks only while it works.
- **A refusal stays in the dialog**, on a line under the question (`ConfirmDialog` takes several
  paragraphs and an `error`): `unsupported` reads "This session can't be closed from here. Close it
  in its terminal.", `conflict` reads the A55 sentence "The session is busy. Try again later."
  (`strings.sessions.busy`, which the rename dialog reads too), and every other code keeps the
  app's words for it (`closeFailure`). The device can take up to about 10 s to answer, and Close
  stays disabled meanwhile. On success the row goes to the Archive by the existing rule.
- `tests/session-close.test.ts` holds the rules, `tests/SessionsPage.test.tsx` the row, the dialog
  in both languages and the refusals, `tests/session-row-menu.test.tsx` the row's menu, and
  `tests/mock-close.test.ts` the mock device.

## The device row

`features/devices/DeviceRow.tsx` draws what `docs/DESIGN.md` § "The device row" rules, on the canvas
and with no rule between two rows; the row's tint reaches 16 px past the column on either side, so
the discs keep to the title's edge. At the leading edge is `DeviceDisc.tsx`: a lucide
`LaptopMinimal` — a rounded screen over one base line, no fill, round caps and joins, stroke 1.5 —
on the disc the agents' marks have (`components/MarkDisc.tsx`), the same glyph on every device
whatever its platform, because the app cannot tell a laptop from a desktop and one honest glyph
beats a wrong guess. The iOS app draws the same path itself, so the two rows carry one mark. The
name is the title, wrapped and never cut, and nothing repeats it: the hostname and the architecture
left the row for the device's page. The status line carries the online dot, which sits with the word
it belongs to, then "online" or "offline", then the platform as a word from `platformLabels` in
`src/strings.ts` — `macos` → macOS, `linux` → Linux, and a platform that table does not know printed
as the device sent it — and then the session count and the latency or last seen, on a line of their
own at 480 px and narrower.

There is no client line (A36, `docs/DESIGN.md` § "A device keeps itself current"): the gateway keeps
every device on the wheel it serves, so the row shows no version and no "Update available", ever. A
third line, `.device-client`, appears only while `update_state` is `updating` ("Updating…") or
`failed` ("Update failed · <reason>"), from `updateNotice` in `src/stores/devices.ts`, and for as
long the disc has the ring a session's mark would have, turning or red. The menu offers **Retry
update** only while the device is `failed` — disabled with a reason while the device is offline or
the gateway serves no wheel — which confirms with the version it would install and sends
`device.update` exactly as A22's Update did. The device page states no client version or build
either: its facts are the hostname where it is not the name, the platform and the architecture, and
it shows the same notice and Retry. `tests/DeviceUpdate.test.tsx` holds the row and its menu to
that, `tests/DevicePage.test.tsx` the page; the mock stages one device whose automatic update failed
so the Retry path is on screen in development. The menu's button (`components/RowMenu.tsx`, which
the accounts' rows share) is faint until the pointer or the keyboard is on the row, and plain, with
44 px to hit, where nothing hovers.

The agents are their logos alone, at the row's trailing edge or, at 760 px and narrower, on a line
of their own under the name, evenly spaced and with no name and no version beside them; each logo is
wrapped in a `role="img"` span whose `aria-label` and `title` are the agent's name, so the row still
reads aloud and a hover still names the mark. Versions live on the device page's agent cards.
`tests/DevicesPage.test.tsx` holds the row to all of it — one glyph per row, drawn as an unfilled
`rect` with rounded corners over a horizontal `line` with round caps and joins, paler with its name
on an offline device, the name once, no hostname and no architecture, the dot inside
`.device-status`, and an agent strip whose text is empty.

## A device's page (A33)

`/devices/:deviceId` is `features/devices/DevicePage.tsx` with its own `device-page.css`. **Show
quota** in the row's menu opens it; the row's own tap opens the terminal. That tap is a link round
the device's name whose `::after` is stretched over the whole row, with the menu lifted above that
box, so nothing in the menu navigates anywhere but where it says. The page repeats neither Rename
nor Revoke.

At its head are the way back (`components/DiscLink.tsx`), which stands in the margin beside the
column from 960 px so that the title keeps the column's edge, the name, and Refresh; at 640 px and
narrower the name has a line of its own under the two. Under the name are the online dot and
`hostname · platform · arch`, without the hostname where it is the name again, whatever its case and
with or without `.local`: a device is named after its hostname until somebody gives it another name.
There is no client version and no build (A36), only the row's "Updating…" or "Update failed ·
<reason>" with **Retry update**. The hostname and the architecture are here alone — the row dropped
both, and this is where someone goes to check them. Then one card per agent with `available` true
(`AgentCard.tsx`, on flat glass), in the device's own order: the agent's mark on its disc, its name
and version, and under it one sign-in line per account. A device with no agents says so and, under
that, what to do: install one there, and it shows up by itself, because the device looks again every
quarter hour.

**The words on an account** are `features/devices/accounts.ts`, pure functions the tests drive
directly. The vendor comes from `vendorLabels` in `src/strings.ts` — `anthropic` → Anthropic,
`openai` → OpenAI, `xai` → xAI, `google` → Google (Antigravity's, A64) — and a provider that table
does not know is printed as the device
reported it. Both methods lead with that name: an account reads *Anthropic account · Max · Max 5x ·
me@example.com*, with every part after the first drawn only when the device reported it, and a key
reads *Anthropic API key*, or *OpenAI API key · api.relay.example* when it goes to a third-party
host. pi signs in per provider, so it is the one agent with two of these lines. The plan word is the
vendor's own with its first letter raised, and everything else the device sent — the tier, the
email, the host, the window's scope — is printed exactly as it arrived, in both interface languages,
because it is data and not the app's own words; the device puts its tier into words itself, so
nothing here reformats one. An agent whose
`accounts` is absent came from a device too old to look, and the card says nothing at all; an empty
list is an agent signed in nowhere, and reads *Not signed in*.

**What is left** is drawn for accounts only, because a key has no plan window to measure. Each
window is a sentence over a bar (`WindowLeft.tsx`), "5-hour · 84% left · back in 3h", two to a line
where 260 px fit each (`QuotaMeter.tsx`). It is named from `window_minutes` — 300 is *5-hour*, 1440
*24-hour*, 10080 *7-day*, with its scope after it as *7-day · Fable*. A sentence too long for its
line breaks between two of its parts, never inside one, and leaves no dot at either end. The panel
beside the session list (`QuotaPanel.tsx`) draws the same component, with the same steps
(`quotaLevel`: amber from 20 % down, red from 5 % down), and both read the same store, so the two
cannot disagree; a window whose reset has passed since the reading is whole again in both.

**Where the fresh figures live.** `hello` and `agents.updated` carry an account without its windows,
so the devices store never holds one. The page asks `device.agents` when it opens, but not before
the app itself is connected: a reload or a link shows the page sooner than that, and the app itself
refuses a request then, which says nothing of the device. When a lost connection is back the page
asks again, and the last answer stands until the next one comes. `useDeviceQuota` keeps the accounts
of that reply in the page's own state, under the key of the request that fetched it — device,
reachability, attempt — so a Refresh or another device reads as *Checking…* without the effect
writing that state itself, and hands the reply on to `stores/quota.ts`, which holds the windows this page
and the quota rings draw. The stored device is never overwritten, which is what keeps the list and the new session page
from being drawn again for limits every quarter hour. An offline device is not asked at all and
reads *Offline · quota unavailable* where its windows would be; a `device_offline` reply says the
same; any other refusal, and a per-account `limits_error`, is repeated in the device's own words
with no bar under it.

## Layout and styling

`src/styles/tokens.css` holds the colours, sizes, radii and shadows, and the stylesheets in
`src/components/` the primitives built on them: `glass.css` the materials (`.glass`, `.glass-flat`,
the thicker `.sheet`, `.ink-glass` and `.danger-glass`), the line each has inside its edge where the
system asks for more contrast (`--contrast-line`), what a system that chooses every colour itself
draws in place of shadows and fills (`forced-colors`), and the `.squircle` corner, `popover.css` and
`overlay.css` what opens over the page, `ui.css` the rest — `.page-card` for the one card of a page
that is a form, `.group-card` for a group of rows on a page, `.group-title` for the caption over
one, `.facts` for short facts on one line, which wraps with no line starting or ending on the dot
between two of them, `.field` and what stands round it in a form, `.segmented`, `.switch`, `.pill`,
`.badge`, `.btn` and the dots — and a file each for the parts that have a component (`MarkDisc`,
`RoundButton`, `DiscButton` with `DiscLink` for one that goes somewhere, `GroupHeader`, `RowMenu`,
`EdgeFade`, `HintRow`, `ComposerBox`, `Loading`). A visual change belongs in those files before it
belongs in a feature. The rules they encode are in `docs/DESIGN.md`, § "Glass, ink and corners" and
§ "Surfaces, rows and controls": one canvas, glass for what floats over it and flat glass for a card
on it, corners that share a centre, one grey to a role of text, one filled primary button per
surface, and sentence case everywhere — no `text-transform` in any stylesheet. One rule in
`src/styles/base.css` keeps code as it was written, with no two marks joined into one and none
narrowed (`tests/code-face.test.ts`). `.segmented` holds for each of its choices the width of its
words in bold (`data-label`, set unseen in `::before`), so that choosing another moves no word and
no edge (`tests/Segmented.test.tsx`).

**The body of the glass is made in its filter.** `blur(9px) contrast(0.015) brightness(1.927)`
leaves a fog of the page, four levels lighter than the canvas, in which a black button is three or
four levels darker and no more: the faintest words on glass have five to lose before they are under
4.5:1. `.glass` has no colour of its own (`--glass-body`) unless the system asks for less
transparency or chooses every colour itself, or nothing can be blurred, because the faint shades
drawn over a half-clear one come out deeper along the rims. The two numbers are chosen to hold where
a browser rounds to whole levels between two functions as well, as Firefox does. jsdom paints
nothing, so `tests/glass.test.tsx` reads from the stylesheets what a reader's settings change about
the materials, and works out from the filter how the faintest words read over a black button.

**A page that is one form** — `/login` and `/connect` — is one
card, `.page-card` on the menus' `.sheet`: 460 px wide at most, 32 px of padding, a corner of 26 px,
a lighter shadow than a panel's and no hairline. At its head is `layout/CardHead.tsx`, the mark over
the page's title. The title is 26 px, and 23 px at 640 px and narrower, where the longest one of the
sign-in card still takes one line, in either language. At that width the card has neither material
nor padding, and what it holds lies on the canvas. It stands in the middle of the window.

**What a form is made of.** `components/Field.tsx` is a field with its label over it and what it
asks for under it, a button on its own line where it has one (`beside`), and once it was refused the
red edge and the reason, which a screen reader hears as the field's description; `refused` marks one
of a pair whose reason is said under the other. A form keeps its last refusal in `useRefusal`
(`lib/refusal.ts`): the sentence and the field it is about, which goes as soon as that field is
changed, or none, and then `FormError` says it at the end of the form until the next try. Which
field a refusal is about is decided beside its words: in `lib/accountErrors.ts` for a change of
password, and in the form itself for the rest. `.field` is 40 px high with a corner of 14 px, and in focus or refused its line and light are
drawn over its edge, so nothing moves. `.check-line` is a box to tick, the browser's own checkbox
drawn as a question's answers are. `tests/Field.test.tsx` holds the field and the rule for a
refusal.

**A class name belongs to one feature.** Nothing here is scoped or hashed, so two features that
pick the same name style each other's markup: the accounts screen called its list rows `.user-row`,
which is the chat's own message row, and its hover tint was what appeared under the pointer on a
message bubble. The accounts screen's rows are Settings' now, with `.account-row` and
`.account-name` for what is theirs alone, and `tests/css-ownership.test.ts` fails the build when two
feature stylesheets take the same root class again — the first class of a selector, which is what a
rule applies to when nothing scopes it. The message bubble is inert, as `docs/DESIGN.md` rules:
neither `.user-row` nor `.user-bubble` has a hover rule of any kind, because a message is a record
and not a control.

At 1024 px and above a conversation and the new session page are two panes with the session sidebar
(`features/chat/Sidebar.tsx`, `sidebar.css`), whose own width is its grid column: `--sidebar-w` (316
px) open, `--sidebar-rail-w` (68 px) folded by hand to its rail (`docs/DESIGN.md` § "The chat
sidebar"). `useSidebarFold.ts` keeps the choice in `stores/settings.ts` as `sidebarCollapsed` — per
account, and false for a stored state without it — listens for ⌘. (Apple systems) or Ctrl+. only
while a page with the sidebar is mounted and wide enough to draw it, leaving key repeats, an input
method's composition and an open dialog or menu alone (the voice assistant's panel is on the menus'
sheet and is neither, so the shortcut works beside it), and lets the width slide only after a fold
the person asked for. When the fold's commit has removed what had focus inside the sidebar, it
focuses the toggle before the browser paints; the rail's Search opens the sidebar with the caret in
its field. The content keeps the width of its state and `overflow: clip` cuts it while the column
slides, so nothing reflows on the way; what a state does not draw is not rendered at all, and the
toggle, the quota, New session and the account button stay the same elements across a fold. The
discs are `components/DiscButton.tsx`, glass round a `TooltipButton`, whose tooltip
(`useTooltip.tsx`) is a portal on the body, hidden from assistive technology. A row with a menu
draws a More button (`SessionLine.tsx`) that opens the row's context menu through `useContextMenu`'s
`openFrom`. The account button and its menu are `features/account-menu/` (`AccountButton` at the
sidebar's foot, on the rail and in `AppLayout`'s top bar; `AccountMenu`; `SignOutDialog`, the one
Sign out dialog, which the Settings row opens too). Below 1024 px the sidebar is not drawn, folded
or not, and the page has the whole width with the way back at the head of it.

**What floats.** A conversation is one scroller from edge to edge with everything else over it
(`chat/ChatFrame.tsx`, `frame.css`): the two `EdgeFade`s its rows dissolve into, then the way back
to the end, then the header and the dock. The column is a layer of its own (`isolation: isolate`),
so the numbers that order them mean nothing outside it. The other pages scroll under a bar with no
body of its own (`layout/AppLayout.tsx`): a fade, and over it the mark, the capsule of tabs, the
voice assistant's disc, which is not drawn where the account is offered none, and the account, in a
box that takes no pointer, so what shows between them can be read and pressed; `scroll-padding-top`
keeps a focused control clear of it. A page is a column of `--page-w`, 800 px unless it says
otherwise.

**Dialogs.** A dialog (`components/Modal.tsx`, `overlay.css`) is that sheet with nothing showing
through, a corner of 30 px over a shade. Its body scrolls and dissolves at both ends, so no line is
drawn over the buttons; they stand together at the end, the way back first and then
`variant="primary"`, or `"danger"` where it ends or deletes something. At 640 px and narrower it
stands at the foot of the window with its lower corners square. `tests/Modal.test.tsx` holds the
material, the corner and the buttons.

**Narrow windows and large text.** A dialog's footer (`.modal-foot`, `components/overlay.css`) puts
its buttons on more lines when they do not fit, and a label too long for the width wraps inside its
button, which grows to hold it; its least height is the button's usual one, so where there is room
nothing changes. The rows of the folder dialog wrap as well: once a row has no 10em left for the
path, New folder goes under it, with less than 7.5em for the name being typed Create and Cancel go
under that, together, and Open home folder goes under Retry where the two do not fit on one line.

In the top bar the tabs give way first: each label (`.tab-label`) is cut short with an ellipsis, on
a phone once the space around it is used up, and the columns either side of the capsule are never
narrower than what they hold, so the account button is never covered and the page never scrolls
sideways. In English, whose names are longer, a bar with the voice assistant's button brings its
ends nearer the edges below 360 px and leaves the mark out below 344 px. A page's head
(`.page-head`, `layout/layout.css`) gives its title the room the actions leave, and only when not
even the title's longest word fits beside them do the actions go under it, a button's label wrapping
inside it — so at the usual sizes no page's head moves, and with large text Add device or New
session never widens the page. A button beside the title, and the way back beside a device's name,
stay level with it however large it is.

On the Sessions page the search keeps 200 px of its line and a device's name is what is cut there,
and where the filters have a line of their own they wrap onto another. A device row's height is a
floor: with large text its lines wrap onto lines of their own and the row grows to hold them. A
device's name in its row is drawn in full, never cut short: it wraps at its spaces and after "-",
"_" and "." (`components/BreakableName.tsx` puts a `<wbr>` there, which adds no text, so the name is
read and named as it came), and inside a word only where that word alone is wider than the line.

In a conversation the title and the line under it are one line each and end in an ellipsis, while
the way back and the controls keep their own width; the two capsules and the cells in one of them
have floors, 44, 40 and 32 px, and no heights. A session row's 64 px is a floor too, in either list,
and its lines are set in em; its title is cut short, never its time, and Close and More stay on the
title's line, which grows with the text. A mark's disc and the circle of an account's initials are
what they hold and the room around it (`agentDisc.css`, `.avatar`): larger text makes them larger,
so a mark keeps clear of its ring and the initials of their edge, and the bar at the foot of the
sidebar grows with the circle in it. The quota rings are drawings among the bar's icons: they keep
their size, and so do the marks in them.

In the composer a word of the row, a file and a command are each a line of text and the room around
it, which comes to 28, 30 and 34 px at the app's own text size, and the field's eight lines are
lines of its own text. "Up next" gives up its words by the width of the bar (the container
`composer-bar`) and not of the window, at 24.9em of its own text, which is the bar of a window 380
px wide.

On the new session page a name in the sentence and the path being typed are lines of text with the
room around them as well, 22 and 38 px, and an agent's pill is its mark and the room around that, 40
px. What such a line has no room for goes on another instead of being cut: the words beside a name
in the sentence (the container `start-sentence`, at 20em); in the folder's panel the time a path was
used, under the path (`start-folders`, at 19em), where the list is then no taller than what keeps
the panel inside the window; and in a pill what it says of an agent that is not installed, under the
name. A file's badge is as large as its letters make it (`fileChip.css`).

Set what goes by the text in em, and never work it out of a `--fs-*` token: a browser that enlarges
the text alone, as Firefox can, makes an em larger and leaves the token's px as they are. Only in a
`line-height` does Firefox enlarge the px as well, so a line's height is in em alone and the room
around it is padding (`tests/large-text.test.tsx`).

## Known gaps

- Real Web Push delivery, speech to text and attachments have not been exercised in a browser
  against a real gateway.
- The A47 badge on an installed web app's icon, from the page or from the service worker, and
  `session.seen` against a real gateway have not been exercised.
- Two corners of the approval card are untried: the session-scoped middle option, and an approval
  for a command rather than an edit.
- `session.delete` and renaming a session exist in the protocol and the device implements both, but
  the web UI has no entry point for either.
- The session-flow changes — brief pages and the fetch on opening a tool row (A60), the newest page
  beside the subscribe, the stale copy, where a conversation opens and the reading position, and
  Close on a row a terminal holds (A61) — are covered by the vitest suites and the mock, and have
  not been driven in a browser or against a device that speaks A60 or A61; jsdom lays nothing out,
  so how the opening settles while real Markdown arrives is untried.
- "Back to latest" giving way to a pending card and the field that fits its placeholder are covered
  by the vitest suites only: jsdom has no `IntersectionObserver` and no layout, so the suites drive
  a fake observer and a simulated text width, and neither has been driven in a browser at 390 px or
  320 px, in English or in 中文, or measured in Safari or Firefox.
- The permissions of A65 and the notice of A66 are covered by the vitest suites and have not been
  driven in a browser or against a gateway that names a provider: how the dialog lays out at
  390 px and 320 px, in English and in 中文, is untried.
- In a session list of more than 60 rows, an update above the rows in sight is untried in Safari,
  whose handling of it is known from its source alone, and so is how a screen reader goes through
  the list.
