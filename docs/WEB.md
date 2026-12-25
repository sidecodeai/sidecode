# The web app

A static single-page app the gateway serves from `web/dist`. React 19, Vite, TypeScript, and
hand-written CSS with no framework. It talks only to the gateway and follows
`protocol/PROTOCOL.md` exactly.

## Screens

| Route | What it does |
| --- | --- |
| `/` | Decides where an open lands and goes there; the `*` fallback does the same |
| `/login` | Username and password sign-in against the gateway, and **Create an account** when the gateway takes registrations (A24) |
| `/devices` | Device list: a computer glyph, the name, a status line of online state, platform, session count and reach, the agents as logos, and — only while an update runs or has failed — "Updating…" or "Update failed · <reason>"; Rename and Revoke on every row, **Retry update** on a failed one; **Add device** with the line on where messages go (A65), the copyable one-liner, the pairing code, its expiry, live handshake steps, and the scan flow beside them. The row itself opens the device |
| `/devices/:deviceId` | One device: the machine's own facts, including the hostname and the architecture the row drops, then a card per agent it found, how each is signed in, and a meter per rate-limit window (A33) |
| `/pair` | Claims the token a host printed as a QR code and shows the same handshake (A23) |
| `/connect` | The page an app sends the browser to when it connects to the account through MCP (A71), one light card that asks Allow or Cancel and sends the browser back to the app; signed out, the login card comes back to it with the app's query unchanged (§ "Connecting an app through MCP (A71)") |
| `/sessions` | Every session across every device: one collapsible group per device, its active rows and then its own collapsed **Archive**, a search, a status filter, an agent filter and a device filter, and **New session** in a right-hand drawer; a right-click on a row offers **Rename** (A55) |
| `/sessions/:deviceId/:sessionId` | The chat: sidebar, timeline, composer, status line; the title renames the session (A55) |
| `/settings`, `/settings/<section>` | Settings (`docs/DESIGN.md` § "The Settings screen"), one page of sections, each at its own address: **General** (`general`: Reading — language, timeline detail, the task board (A62); While you're away — Notify me, "Resume after the limit resets", A35), **Voice** (`voice`: Dictation, the permission to send the audio to the gateway's speech service; polish and its model and strength; the voice assistant — A44, A65), **Connected apps** (`connected-apps`, A71: only where the gateway serves the list — the apps connected through MCP and the access tokens, each with Disconnect, then Create access token) and **Account** (`account`: the identity header — initials, name, `role · connection dot · host` — then Sign-in: Change password for every account but `admin`; then, under no caption, Users for the admin role and Sign out, which asks first). Wider than 760 px a nav of the sections sits beside the one on show, with the footer caption under it — the gateway and protocol versions — and `/settings` shows General; at 760 px and below `/settings` is the list of sections, which a section replaces, with a way back. An address that names no section of the gateway leads to `/settings` |
| `/users` | The admin's accounts screen: the registration switch, one row per account, Reset password / Disable / Delete, and **Add user** (A24). A member who types it lands on Sessions |

## Commands

```sh
cd web && npm ci
```

| Command | What it does |
| --- | --- |
| `npm run dev` | Vite on 5173, proxying `/api` and `/ws` to `http://127.0.0.1:8787` |
| `npm run dev:mock` | The same server plus the bundled mock gateway. Sign in as `admin` / `dev`, or as the member `alice` / `devdevdev`. `RC_MOCK_STT=batch` answers as a gateway whose speech backend transcribes the recording afterwards (`stt.streaming: false`, A57), so batch dictation can be watched. `RC_MOCK_MCP=off` answers as a gateway whose MCP connector is off (A71): its routes are 404 and Settings has no Connected apps |
| `npm run mock` | Only the mock gateway, on 8787 |
| `npm run build` | Typecheck, then build to `web/dist` |
| `npm test` | Vitest |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run lint` | ESLint, flat config |

`RC_GATEWAY=http://host:port npm run dev` points the proxy somewhere else.

## The mock gateway

`mock/server.ts` implements the app-facing half of the protocol — the HTTP API, `WS /ws/app` and
`WS /ws/stt` — so the whole UI can be developed with no gateway and no device. It ships two devices
and twenty sessions covering running, needs-approval, needs-input, errored, idle, paused by the
usage limit,
terminal-controlled, shared through the Claude channel, shared through the Codex daemon, Codex,
terminal sessions on a device that has neither the shim nor the Codex daemon, three sessions whose
CLI exited (`control: "none"`) and two archived by hand, spread over both devices so every device
group has both halves of an Archive under it. Between them they show all five status-dot tones.
One of the two devices advertises all five agents (A25, A26, A64) — the three newest copied from
`protocol/fixtures/objects/agent.grok.json`, `agent.pi.json` and `agent.antigravity.json`, which
`tests/agents.test.tsx` asserts they still equal — and carries one session of each but Antigravity,
which has none, so no session count changes with it: a Grok Build session a terminal holds
inside Grok's leader, which the device has joined (`control: "shared"`, A28), a second Grok Build
session an app started, so its command list can actually be opened, and a pi session on the
`on-request` permission mode its extension enforces. The other device carries a Grok Build agent
whose leader mode is off (`attach_ready: false`) and a terminal Grok session under it, which is
where the leader hint renders. `ses-limit` is the A35 scenario: a Claude Code turn that ran into
the five-hour window, so its history ends with the vendor's sentence as an `error`, a
`turn_completed` carrying `limit`, and the `resume {scheduled}` the device wrote, and its summary
carries the pending `Session.resume` the notice above the transcript reads. Change and Cancel there
reach `session.resume_set` and `session.resume_cancel`, which the mock answers with the session and
a fresh `resume` row; a message sent into that session cancels the resume the way §6.3 says a device
does. `GET` and `PATCH /api/preferences` are served per account, `hello` carries `preferences`, and
a `PATCH` fans `preferences.updated` out to every app socket of the account, so two browser tabs
signed in as the same person follow each other.
Opening the running session plays a scripted turn: streamed thinking, streamed Markdown, tool rows
with a live output box, a failing shell run, two diffs, an approval and a question. Both drive the
turn to completion. Every remote session in the mock plays that whole turn for a message sent to it,
a new session's included (`mock/turns.ts`): the approval, then the question, then the end, and only
the end takes the next queued message; Stop, or a send with `mode: "interrupt"`, cancels whatever of
the turn is still on its way. The shared session plays the A10 path end to end: a send while the terminal is
idle is injected at once and answers with a relayed Allow/Deny approval, a send during that turn is
held as a queue entry and becomes a bubble only when the turn ends and the CLI takes it (A19), and
`session.set`, `session.stop` and `session.takeover` answer with the errors the contract specifies.
Its history also carries a question the terminal answered first, so the card reads "Answered in the
terminal" (A20). The shared
Codex session plays the A11 path: it opens on a turn the terminal started, a send steers that turn
(`accepted: "steered"`), `session.set` applies, Stop interrupts, and a command approval offers all
four daemon decisions. Its history carries a request the TUI answered first, so the card reads
"Answered in the terminal". A send is answered at once and the `user_message` echoed 400 ms later under the
request id, the way a device behaves (A12), so the pending bubble is visible in development; a
message queued during a turn is dequeued when that turn ends and keeps its id, while a turn the mock
starts itself, such as a `first_message`, mints its own block id and exercises the app's fallback.
Queues follow the device's A43 rule (`mock/queue.ts`): `ts` order with no two entries alike, a send
carrying `queue_ts` held under it, anything else at the end, an `attachments` count on an entry
sent with files, `bad_request` for a malformed `queue_ts`, and `not_found` from
`session.queue_remove` for an id the mock no longer holds. `ses-vite`, which waits on an approval
and so queues every send, starts with three queued messages, the middle one with two files, so the
Up next chip, its list and an edit can be tried at once. It also starts with the red dot of A47
(`unseen: true`, the only session that does), and every scripted turn marks the session it plays in
when it stops to ask or ends, the way the gateway does (`mock/unseen.ts`, below).
`session.set` with a `title` is the A55 rename (`mock/rename.ts`): the name is normalised as §6.3
says (control, format, surrogate, line and paragraph separator characters become spaces, the emoji
joiners U+200C and U+200D excepted), answered at once when it is the one the session holds, and
otherwise kept — a Claude name that another live Claude session on the device has gets a ` (2)`, so
the reply's title differs from the request — after the 1.5 s the device needs to type it into a
terminal it is attached to. Both refusals come from state, as on a real device, and never from the
name that is typed: `unsupported` from "Nightly perf sweep" and "Refactor relay routing" (a live
Claude the device cannot reach), "Bisect the ingest regression" (Codex with no daemon), "Drop the
legacy ingest path" (an archived thread) and "Profile the wheel build" (Grok Build, which lists no
`rename` where its leader is off); `conflict` from "Wire the channel shim" while its terminal is
busy — send a message into it, and it waits on an approval until that is answered. A rename neither
moves `updated_at` nor emits a `meta` row. Every agent the mock lists carries `rename` except Grok
Build on the device whose leader is off.
It knows two accounts (A24), `admin` / `dev` and the member `alice` / `devdevdev`, with the
registration switch closed and the account routes of 3.9 behind the admin's role, so the sign-in
form, registration, the Users screen and a member's Settings can all be driven with no gateway. The
scripted devices are the admin's: a member's `hello`, device list and session list come back empty,
a subscribe naming one of the admin's sessions answers `not_found`, and a pushed frame reaches only
the account that owns the device it is about. Pairing walks
`waiting → enrolled → online → agents` over about six seconds, and the speech socket returns
scripted partials — none on a socket opened with `partials=0` (A57) — and a final transcript. One of the two devices runs the build `/api/config`
reports and the other the one before it, so the list shows a row with nothing to do beside a row
offering Update; `device.update` is accepted, flips that device to `updating`, and brings it back on
the new build six seconds later, which is what its `hello` would report (A22). Both halves of
pairing by scanning are there (A23): `POST /api/pairing/requests` mints a claim token for a host,
`POST /api/pairing/requests/{token}/claim` mints its pairing code and starts the same progress, and
the host's status poll answers at once instead of holding a connection for 25 s the way the gateway
does — nothing in the app polls it. Every agent carries the accounts of A33, and the two devices
between them hold each shape a device page can meet: a Claude Code Max account with a tier and three
windows, a Codex `pro` account whose five-hour window is 84 % spent, so one meter is drawn in the
attention colour, an xAI account the leader exposes no windows for, pi's two providers — an
Anthropic subscription and an *OpenAI API key · api.relay.example* — and on the other device a
Claude Code signed in nowhere, a Codex account whose windows failed to read, and a Grok Build the
machine's older client never looked at. Antigravity's Google account, with the four windows `agy`'s
usage query reports — five hours and a week for each model group — is in the reply alone, since the
device reads nothing of `agy`'s sign-in for `hello`, which carries no account (A64, A68). For the
others `withoutLimits` in `mock/fixtures.ts` is what divides them:
the device list and `hello` carry the accounts alone, and only the reply to `device.agents` carries
`limits`, `limits_error` and `limits_checked_at`, 900 ms later, so the page's *Checking…* state is
really seen. The mock and the tests share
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
  lib/         HTTP client, app socket, formatters
  stores/      zustand stores; timeline.ts is the pure event -> renderable-items reducer
  components/  buttons, modal, drawer, popover, context menu, tooltip, segmented control, status dots
  layout/      the signed-in shell, the mark, and the landing rule
  features/    login, devices, sessions, chat, voice, live, consent, settings, connect, connected-apps, users, account-menu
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
property access, so a component keeps writing `strings.composer.send` and needs to know nothing.
Two things follow from that. A change re-renders every open screen because `App` carries the
language as the key of its `<Routes>` — the socket and the session probe sit above it and are not
disturbed. And **no module may read a string at import time**: a table built at module scope
(`const TABS = [{ label: strings.nav.devices }]`) keeps the language the app booted in.
`src/layout/AppLayout.tsx` and `src/lib/errors.ts` build theirs inside a function for exactly that
reason.

`src/strings.zh-Hans.ts` is typed `StringTable`, so the compiler refuses it the moment a key is
added or renamed in English, and `tests/language.test.tsx` walks both tables to catch a missing
nested key that the type cannot see. The functions in the table (`archiveGroup(n)`,
`status.workingQueued(agent)`, `format.minutesAgo(n)`) are translated as functions, which is how
"3m ago" becomes "3 分钟前" while the number stays where it is.

Only the app's own words are translated. Everything the device reported — agent output, device
names, paths, branches, and the model, effort, permission and speed **labels** the agent's own
lists carry — is drawn as it arrived, so the composer's chip reads "Sonnet 4.5 High" in both
languages. The product is SideCode in English and 随码 in Chinese; "Claude Code", "Codex", "Grok
Build" and "pi" stay in Latin script, and each of the two interface languages is always named in
its own script.

## The icon

`public/icon.svg` is the source: a near-black rounded square with three white dots at the corners of
a downward-pointing triangle, joined by grey bars that stop short of the dots. It matches the iOS
`AppIcon` and `src/layout/Mark.tsx`, the same drawing inlined for the topbar, the login card and the
chat sidebar. `icon-192.png`, `icon-512.png` and `icon-maskable-512.png` are rendered from it in a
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
  ignored), and the status line reads "Recording · transcribed when you tap Done" (录音中 ·
  点完成后转写) where live mode says "Transcribing live · edit before sending". Each segment's final
  transcript is held, and once the last one arrives the held texts and it, joined with a space as
  segments always are, are appended in one step to whatever the field holds then — words typed
  meanwhile stay first, as for a job that lands in the background — before polish runs as usual.

The control row then holds the listening row (`VoiceControls`) and exactly one thing in Send's slot,
at Send's size: the button **Done**, disabled until the socket is listening. Done sends `stt.stop`
and leaves the transcript in the field — nothing is ever sent by the act of stopping the recording —
and the click is answered in that same slot at once. The capsule gives way to Send's pill holding a
spinner (`WorkingPill`, the class `.working-pill`), which is not a button and not a disabled one
either, so nothing in the row takes a click while `stt.final` is on its way; the status line reads
"Finishing the transcript" until it lands, and the elapsed clock stops at the click. There is no
Cancel — a dictation you do not want is Done and then edited or cleared like any draft — and no time
limit; a long dictation is cut into segments whose transcripts are joined in order. Reaching for the
field takes it back and stops listening: a keystroke does it, and so does a pointer down on the
field itself, which is how a person stops the dictation to read what was said. A live dictation
ends there with the words recognised so far already in the field. A batch one has written nothing
yet, so reaching for the field — listening, or after Done while the words are on their way — hands
it to the job store instead, exactly as leaving the session does (`useVoice().takeover()`): the
open segment is stopped and its final awaited, and the composer is free at once. Send's slot holds
the spinner, with "Finishing the transcript" above the field, only until the person types; then
Send is theirs again while the status line keeps saying the words are coming, and the transcript
is appended after whatever was typed when it lands, then polished under the job store's rules. A
composer that is disabled mid-dictation (the device goes offline, the terminal takes the session)
hands a batch dictation on the same way. The field's own programmatic focus — taking a command
row, say — is not a pointer and ends nothing. The mic is hidden entirely when the gateway reports
`stt.enabled: false`. Before any of this a press asks for the dictation permission, and while a voice
assistant call holds the microphone it says so instead (§ "The AI features' permissions (A65,
A66)").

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
the same banner. Typing does not clear it — `drop`, which every edit calls, keeps a job that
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

**The listening row** (A57, both modes) is a scrolling waveform that fills the row's free width, the
elapsed timer right after it — `m:ss` in whole seconds, monospaced so it never jitters and as wide
as `59:59` from the start, so nothing moves at ten minutes, stopping at 59:59 — and Done's slot.
The waveform (`Waveform.tsx`) is a canvas hidden from assistive technology:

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
  so ordinary speech spreads over the range and only loud syllables reach the top; bars stay within
  60 % of the 34 px row, centred, and fade out over the leading 24 px. Silence is a gliding row of
  dots.
- `WaveformCanvas` (`waveformCanvas.ts`) draws one `requestAnimationFrame` at a time at the
  device's pixel ratio, in the canvas's own CSS colour (`.voice-meter`'s `--ink`, read back every
  half second, so a theme reaches the bars). It starts only once a `ResizeObserver` reports a size,
  stops while the page is hidden and for good when the row unmounts.

The waveform and the timer fade in from 0.98 scale over 180 ms, appearing with the status line in
one render. At Done the glide decelerates to a stop over 200 ms and no bar arrives, and the timer
cross-fades in 150 ms to "Transcribing…" (转写中…, the session row's `rowTranscribing`), which ends
where the timer ends and covers the waveform's tail, so nothing in the row moves. The bars under
the label and its clearance are gone within 80 ms, ahead of the label; against that edge
every bar is whole or not drawn at all, judged where it stands as the cover closes, so none slides
back out while the glide slows and no faint sliver is left there. The bars that remain dim
to 0.35 while a highlight, `0.35 + 0.65·exp(−((x − sweepX) / 36)²)`, travels over them, from 36 px
before the first to 36 px past the last — the label's leading edge less its clearance — at a
constant speed, and starts over at once, one pass taking `max(1.4 s, (barsEnd + 72) / 480)`, so
it lights bars for nearly all of every pass. Done's slot keeps Done's width for as long as the row
lasts (a hidden sizer), so the spinner sits where Send will be and the waveform never changes size.
Once the words are in, the ordinary row takes the slot back in the same render as the listening row
goes and the status line changes, so the composer moves once. Under Reduce Motion
(`useReducedMotion`, read by the waveform) the bars step one slot per window with no glide and no
growth, rest dimmed without a sweep, and the timer gives way to the label without a fade. The
styles are `src/features/voice/voice.css`.

**While dictation runs, the field follows the words** (`docs/DESIGN.md` § "The composer"). The
field grows with its content to 220 px and scrolls inside after that (§ "Behaviour worth knowing",
**The field fits what it shows**), and a dictated write brings no caret with it, so a long
transcript used to sit on its first screen until Done. Each transcript write — every partial, and
the final one that lands as the run ends — now sets `followTail` in `Composer.tsx`, and the effect
that measures the field reads the flag once and puts the last line in view by setting `scrollTop`,
never animating it. Typing sets nothing, because a caret keeps
itself visible, and neither does a polished answer or an Undo: those are the person's draft again.
A batch dictation (A57) writes once, at its end, and that write follows its tail the same way;
while it listens there is nothing to follow.

## Background dictation

A dictation that has had Done tapped belongs to `useDictationJobs` (`src/stores/dictationJobs.ts`),
not to the composer, which `ChatPage` remounts per session (`key={key}`). The ruling is
`docs/DESIGN.md` § "The composer", **Dictation keeps going when you leave**; this is the web side:

- `useVoice` takes an `onDetach` option. When the composer unmounts while the controller is
  listening or finishing, it asks `onDetach` for a sink, tells a listening run Done (implicit Done)
  and keeps its sockets, timers and segments alive; the sink replaces `onTranscript`. With no sink
  the run is torn down as before. `onTranscript` and the sink also get `interrupted`, true for a
  failed socket or a gateway that never answered within 30 s.
- `Composer` hands over `handoff(key, { base, applied, plan })`: the partial words leave the draft
  if it still equals `applied`, the job is `finishing`, and the final transcript is appended to the
  stored draft with `mergeDraft` before polish starts (`useDrafts.setText`, the store the draft
  already lives in). The model plan (model, strength, context) is frozen at that moment.
- Polish runs through the store for every dictation, in the open composer too. The store reads the
  draft when the answer arrives, never a component's ref, and applies it with `applyPolished`, so an
  answer that finds the draft changed is dropped and a late one can never overwrite newer typing.
  The request carries an `AbortController`: `drop` (an edit, a send, a new dictation) and sign-out
  abort it. This fixes the stale-closure bug where an unmounted composer's `textRef` was compared.
- The composer reads its job: "Finishing the transcript" / "Polishing…" in the status line and the
  spinner in Send's slot while one runs, and the Polished · Undo or failure note once it is ready.
  A new dictation is not offered while a job of that session is finishing: the mic is disabled
  until its words have landed, since a session has one job. Starting one drops a polish still out.
- Each dictation is a run of its own inside `useVoice`, with its own sockets, segments and timer;
  the composer follows one run, and a run it hands on keeps going and reports to its sink. That is
  how the job store can take a run over while the composer stays on screen.
- A57: a batch dictation is handed over at a switch, and also when its field is reached for or its
  composer is disabled. It has written nothing into the draft, so `applied` equals `base` and there
  are no live words to take out; the sink gets the held segment texts and the last final joined,
  in one write, through the open field's gate, and to the draft set aside when the field is
  editing a queued message the dictation did not start in. `Handoff.mode` becomes the job's
  `mode`: typing while a batch job is finishing (`drop`, called by every edit) never drops it but
  sets `typedOver`, which gives Send's slot back, and the transcript is appended after the typed
  words. A live job keeps the slot as before. A final that never comes, or a failed socket, ends
  the job interrupted with the held segment texts kept, or with nothing written when none were
  held, and with the notice the composer shows.
- `DictationRowLabel` draws the session row's trailing label in `SidebarItem` and `SessionRow`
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
before; the status line then reads "Polishing…" while `POST /api/polish` is out with the dictated
span alone — the `dictation` bookkeeping already knows where it starts — the model, the strength,
`language: "auto"` (the gateway transcribed the words and detected their language, A44) and the open
session's last twenty `user_message` / `assistant_text` blocks, oldest first, each trimmed to 4000
characters (`src/features/voice/polish.ts`, pure). The answer replaces only that span, never a
character the person typed, and "Polished · Undo" sits under the field until the next edit or send;
Undo puts the dictated words back. A failure leaves the words and shows "Polishing failed, your
words are unchanged" for a few seconds. While the request is out the spinner Done became stays in
Send's slot: Send is not drawn, Enter does nothing — it is Send, so it waits with it — and the `⋯`
menu beside Send, whose only item is a send, is not drawn either. The slot becomes Send the moment
the field holds what will be sent: the polished words when the answer lands, the dictated ones when
the request fails, and the person's own the instant they type over the wait, which drops the
request. Which of the three the slot holds is one pure function of the dictation state and the
polish phase (`src/features/voice/primarySlot.ts`), read by the listening row and the ordinary row
alike. Nothing is ever sent by itself: polished text is a draft like any other.

**The mock** reports `polish.enabled: true` with `provider_name: "Example AI"` (A65), serves two models, and polishes with a 600 ms delay by
dropping "um"/"uh", merging doubled words, capitalising and closing the sentence, so the whole flow
can be watched; its speech-to-text final transcript carries fillers on purpose. Tests cover the pure
helpers, the slot over every pair of phases, the composer flow (success, failure, the slot and the
Enter key while the request is out, a typed edit that drops it, undo, both disabled cases), the
settings group in both gateway states, the per-account keys and the three protocol fixtures.

## The voice assistant

`src/features/live/` is the panel of the experimental voice assistant (`docs/LIVE_ASSISTANT.md`,
§ "The web panel" has the detail). Its entry is a button in the top bar and in the chat and
terminal headers, and it renders nothing unless `GET /api/live/status` says the assistant is enabled
for the account; Start is offered only when the status also says a call can start, and an account
that cannot have one is told why in place of Start. The call (the microphone, the audio context and
`WS /ws/live`) is page-level state in `liveCall.ts` and a store, not a screen's, so a change of route
leaves it alone, and it ends when the person hangs up, the gateway ends it, the account changes or
signs out, or the page is closed. Each call's conversation is kept in this browser's `localStorage`
under the signed-in account, the newest 20, and never goes to the gateway. The player (`player.ts`)
is the only jitter buffer in the path, since the Live API's audio arrives at real time. Tests are in
`tests/live/`; they run the panel against a fake socket and fake audio.

Start talking asks the gateway for the status again and, without this browser's permission for the
service it names now, asks for it before anything is dialled; Settings › Voice ends with the Voice
assistant switch, which withdraws it and hangs up (A65, § "The AI features' permissions (A65,
A66)").

## The task board (A62)

The gateway keeps, for each conversation an app of the account has opened, a short list of what
the person asked for and where each request stands, made by the operator's language model from the
conversation's recent rounds (`protocol/PROTOCOL.md`, A62). The web shows it and asks for it; it
makes nothing itself.

- **Whether it is offered.** `hello.board` lands in the connection store as `board`: null before a
  `hello` and on a gateway older than A62, which offers no board anywhere; `{enabled: false}` hides
  the chip, and the Settings switch cannot be turned on there and says "This gateway has no task
  board model configured" (此网关未配置任务看板模型), though a board that is on can still be turned
  off. `GET /api/config` carries the same object.
- **The copy.** `src/stores/board.ts` keeps each conversation's board and its status by session
  key, in memory only. `board.get` is sent only once the conversation's `session.subscribe` has
  answered, never beside it — on opening it and after a reconnect subscribed it again, because the
  gateway lets a socket watch a board only while it is subscribed — and when the page comes back to
  the front with it open
  (`features/chat/board/useBoardRequests.ts`, with `useFrontConversation` answering whether the
  page is in front); `board.refresh` is sent when the account's `task_board` turns on, here or in
  another app, so the open conversation is followed at once. One `board.get` per conversation is
  out at a time. The gateway numbers every write of any board from one counter, so a
  conversation's `revision` only grows, by steps of any size, even across a board deleted and made
  again. A reply or a `board.updated` whose board has a lower `revision` than the one held is
  dropped whole, its status included; one with no board clears the copy and its status is taken,
  since the gateway then holds none; `board.refresh` answers a status alone, which is taken. A
  state the build does not know reads as `stale`,
  and a reason it does not know as its state's generic line. An `unsupported` refusal takes the
  chip away. A preference that is off, or absent, turns every copy `off`, because the gateway has
  deleted every board of the account; sign-out empties the store, and so does a `hello` for
  another account.
- **The chip** (`BoardChip.tsx`) sits in the conversation header between the Todos chip and the
  usage chip, in both timeline details: the Todos chip's look with a `ListChecks` glyph, "Tasks 3"
  (看板 3) with the count of doing and to-do items, "Tasks" (看板) while the board is off,
  unavailable or has nothing open. At 480 px and narrower the usage chip gives way to it, and the
  Todos and Tasks chips are their glyph and number alone — "1/4", "3", or the glyph by itself while
  nothing is open — with the words and the chevron hidden (`HeaderChipFace.tsx` and the phone rule
  in `chat.css`), so the conversation's title keeps its room: at 390 px the two chips once left
  "Fix flak…" of it. Each chip names itself with its `aria-label` ("Todos", "Tasks 3"), so its
  accessible name, its pill as the target and the panel it opens are the same at every width;
  `tests/header-chips.test.tsx` holds both faces and reads the rule.
- **The panel** (`BoardPanel.tsx`) is the chip's popover, aligned to its end, about 360 px wide and
  at most 60 % of the window tall with the items scrolling, nearly the window's width on a phone. It
  is headed "Task board" (任务看板) and, while the gateway keeps the board (current, updating or
  stale), offers Refresh (刷新) and a menu with Start over (重新整理) and Turn off in Settings
  (在设置中关闭), which leads to `/settings/general`. The menu opens inside the panel, since a
  popover of its own would close the panel; Start over asks first, in the panel, "Rebuild the board
  from the latest rounds? Its current tasks are replaced." (根据最近几轮重新整理看板？当前任务会被替换。)
  with Cancel focused, and only then sends `board.refresh` with `rebuild: true`. The items stand
  under Doing (进行中), To do (待做) and Done recently (最近完成), in the gateway's order, a group
  with nothing in it not drawn, each one line of plain text that wraps behind a quiet glyph: a dot
  in the running tone for doing, a hollow circle for to do, a check for done, done items in the
  secondary ink. Item text is never Markdown, a link or markup.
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
| `unavailable` / `unsupported` | No chip | – |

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
- **Settings › General › Reading** ends with the **Task board** row (`settings/TaskBoardRow.tsx`): a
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
account, and when a conversation asks), `tests/board-panel.test.tsx` (the chip, the groups, plain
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
  for the service named now, or does nothing when the assistant is no longer available, the page
  is closing or the account changed meanwhile (`features/live/startCheck.ts`). Closing the panel
  before the answer comes cancels the start, so no call opens after it is closed
  (`useStartTalking.ts`). Agree and continue
  starts the call; Not now starts nothing. The screen is drawn inside the panel
  (`LiveConsent.tsx`). Settings › Voice ends with **Voice assistant** (语音助手,
  `LiveSettingRow.tsx`), drawn wherever the gateway offers the assistant or the permission is held:
  a switch that reads the permission, asks when turned on and, turned off, withdraws it and hangs up
  a call that is open.
- **The task board's** permission is the account's `task_board`, as § "The task board (A62)" says:
  its disclosure and its Settings note name the model provider, and the disclosure's fourth point
  says the permission is the account's on every device, kept at sign-out and withdrawn by turning
  the board off.
- **A microphone the call holds** (A66). A press of the microphone while a voice assistant call is
  connecting or live records nothing and says "The voice assistant call is using the microphone.
  Hang up to dictate." (语音助手通话正在使用麦克风。挂断后才能语音输入。) under the field, with
  **Hang up** (挂断), which ends the call, and **Close** (`chat/MicHeldNotice.tsx`). It stays until
  one of them is used or the next dictation begins.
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

- **`/connect`** (`features/connect/`) is a route of its own outside the app's shell. The
  navigation that arrives from the app's site carries no session cookie (SameSite=Strict), but the
  page's own requests do, so whether anyone is signed in is the answer to
  `GET /api/connect/request` with the query exactly as it arrived: a 401 signs the tab out, and
  the app takes the browser to the login card with `from`, which returns to `/connect` with the same
  query after a sign-in or a registration. While the request is read the page shows the app's
  spinner. A 400, or the 404 of a gateway whose connector is off, is M13 alone on the card. A
  `redirect` (a refusal the gateway sends back to the app) is followed at once with
  `window.location.assign`. A request is the card: the mark, M1 as the heading, M2, M3 only for an
  unverified app, M4 over M5–M8 as a list, M9, M10, then Cancel (M12) and Allow (M11, primary), and
  M24, which signs out and comes back through the login card. Nothing is focused for the person.
  Allow and Cancel post `POST /api/connect/decision` and follow the `redirect` it answers; both
  hold while it is out, a 400 or 404 (a ticket the gateway no longer honours) is M13, a 401 signs
  out, and any other failure says the app's generic sentence and gives the buttons back. Only an
  `http` or `https` address is ever followed (`leaveTo.ts`); any other is M13. The card is at most
  460 px wide, breaks a long name, host or account anywhere, and its buttons wrap and grow with
  large text.
- **Settings › Connected apps** (`features/connected-apps/`, `stores/connectedApps.ts`) is a
  section between Voice and Account, shown once `GET /api/connected-apps` has answered; a 404 hides
  it, and its address then leads to `/settings`, while until the answer it waits rather than
  leading away. Its title is M14, its sentence (and the narrow list's) M15. Each app is a row: its
  name with an Unverified badge (M20) for an unverified one, then its host, M17 and M18 or M19, the
  dates long and in the interface language, and Disconnect (M21), which asks with M22 in a
  confirm whose title and button are M21; the row goes once the gateway answers 204, or 404 for an
  app it no longer knew. No app is M16. Any other failure is the app's generic sentence with Retry.
  The list is read each time Settings opens and forgotten at sign-out.
- **Access tokens**, for an assistant that asks for a key instead of a sign-in page. An access
  token's row (`kind: "token"`) has the Access token badge (M30) instead of Unverified and no host,
  and says M17, M18 or M19, then when it expires (M31). Under the list, on a surface of its own,
  **Create access token** (M25, with M26 as its sentence) opens a dialog (`CreateTokenDialog.tsx`):
  M25 as its title, M26, the name (M27, 1–60 characters, focused), M4 over M5–M8
  (`connect/Abilities.tsx`, the connection page's own list), M9 naming the typed name (an ellipsis
  while it is empty), M10, then Cancel (M12) and Create (M28), which waits for a name.
  `POST /api/connected-apps/tokens` answers with the token this once: the dialog then says M29 and
  shows the token and the server URL (M32, the gateway's `public_origin`, or this page's origin
  where it reports none, with `/mcp`), each whole with its own Copy (M33, which reads Copied for a
  moment; the token's is focused), and Done (M34). The list is read again at once. A 409 (ten live
  tokens) is said in the gateway's own sentence, anything else in the app's generic one, and the
  form stays as it was. Copy and Done are `common`'s words, which read the same as M33 and M34.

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

- The composer's control row is, from the leading edge, the Up next chip (only while something is
  queued), the model card and the permission-mode picker (`ComposerBottomRow` in
  `src/features/chat/Composer.tsx`). The language menu that followed the permission mode is gone,
  with the `sttLanguages` prop chain from `ChatPage` down to it. The web keeps the words; the phone
  draws the same row as icons.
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
conversation, so it is not drawn in their bubble at all. `Timeline`'s dispatch sends it to
`blocks/AgentMessageRow.tsx` instead of `UserMessageRow`: a muted block on the quiet surface, at the
full width of the content and on the left where the agent's own prose is, captioned "from another
agent" above the text (`chat.fromAgent`; the terminal caption is `chat.fromTerminal`, "terminal",
and both are translated). `UserMessageRow` keeps only the person's own messages and has no variant
left for an agent to borrow. `Trigger` is one exported union for `source` and
`turn_started.trigger` — `remote | terminal | queue | agent` — and nothing in the stores switches on
it beyond the type, so an `agent`-triggered turn behaves as a terminal one. The mock's terminal
Claude session carries one such message, so the block and the bubble can be compared on one screen;
the optimistic-send reconciliation only ever matches `source: "remote"`, so an agent row is never
mistaken for the browser's own echo.

These are the agent's workings rather than something written to the person, so **Simple does not
draw them**, and the jump-to-latest count does not count them there. `drawnAt` in
`src/stores/timeline.ts` was keyed by `kind` alone; it now reads `source` as well, through
`isAgentMessage`, and both the rows and the count follow from that one function.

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

**The notice sits above the transcript.** `ChatPage` draws `ResumeNotice` between the header and the
timeline whenever `session.resume` is set, and nothing else changes: the status dot still reads the
session's state, which is `idle`, because the pause is what the notice is for. It reads "Paused by
the usage limit · resumes 3:50 PM", with "about" when the device estimated the time and "second
try" / "third try" appended from `attempts`. **Change** opens a popover holding one
`datetime-local` field prefilled with `at` and bounded to between a minute and eight days away; the
form is `noValidate`, so the refusal is this app's sentence rather than the browser's own bubble,
which no two browsers word the same. **Cancel** sends `session.resume_cancel` at once, with no
confirmation. Both answer with the session, and nothing is guessed in between: a failure leaves the
notice where it was and says why.

**The timeline says what happened.** `TurnEndRow` draws a `limit` end as a notice — "Ended at the
usage limit · resets 3:50 PM", and without the time when `resets_at` is null — rather than as the
red "Turn failed" an ordinary `error` stop gets. `ResumeRow` draws the device's steps in the same
voice, and `fired` draws nothing at all: `isRenderable` in `stores/timeline.ts` drops it before it
becomes a block, because the moment of resuming is the prompt in the person's bubble. That prompt is
a `user_message` with `source: "resume"`, drawn by `UserMessageRow` under the caption "Sent for you
after the limit reset", and a `turn_started` with `trigger: "resume"` moves the session exactly as a
remote turn does. None of these are the agent's workings, so **Simple keeps all of them**.

`src/features/chat/resume.ts` is the one place the words and the bounds live: `timeText` (the
viewer's zone, the clock face of the interface language, the date added when it is not today),
`resumeNoticeText`, `limitEndText`, `resumeRowText`, `resumeBoundError` and the two
`datetime-local` conversions, which go through the local calendar rather than `toISOString` so the
field never shows a UTC minute. All of it is pure and takes the clock as an argument, so
`tests/resume.test.ts` reads a fixed afternoon rather than whatever time the suite runs at.

## A red dot and the app icon badge (A47)

The ruling is `docs/DESIGN.md` § "A red dot for a session that stopped and waits for you"; the wire
is `Session.unseen`, `session.seen` and `rc.badge` (PROTOCOL §4.4, §6.2, §3.7). The mark is the
gateway's. The app never sets or clears it: it draws what the last `hello`, `session.updated` or
subscribe reply said, and it tells the gateway when the person has looked.

**The dot.** `src/components/UnseenDot.tsx` draws it on the row of every session whose `unseen` is
true — `SessionRow` on the Sessions page and `SidebarItem` in the chat sidebar, which became a
component of its own because each row needs its own id. It is the `.unseen-dot` primitive in
`ui.css`: 8 px (`--unseen-dot`), `--danger`, and absolutely positioned inside the title's line, so it
is centred on that line and moves nothing when it comes or goes. Each list says where its gutter's
centre is with `--unseen-reach`, the distance back from where the title's line starts: half the
Sessions row's leading padding (20 px, 16 px at 640 px and below), and in the sidebar half of a new
20 px leading padding plus the status dot (`--status-dot`, 7 px) and the gap after it. The sidebar's
rows keep that gutter whether or not a dot is in it, so their status dot and text sit 12 px further
in than before A47 and the dot touches neither the row's edge nor its status dot. The dot itself is
`aria-hidden`; the row's button names a hidden sentence beside it with `aria-describedby`, so a
screen reader hears the row and then "not yet opened" / "未查看" (`strings.sessions.unseen`), never
the words in the middle of the row's name.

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
`sections.ts` (General, Voice and Account), routed under `/settings/*` — `/settings` itself is the
index, an address ending in `/` names the same section, and an address that names no section leads
back to it. The page is the nav (`SettingsNav.tsx`), the section, then the
footer caption (`SettingsFoot.tsx`), in that order at every width, so the caption is read and
tabbed to last; the narrow screen's list of sections is `SectionList.tsx`, each section's way back
and title `SettingsSection.tsx`. Which shape a screen gets — the nav beside the section wider than
760 px with the caption under it, the list and a section alone at 760 px and below — is
`settings.css`'s alone; nothing measures the window, and nothing is drawn out of the order it is
read in.

**The Settings header and the Account section.** The header (`features/settings/IdentityHeader.tsx`)
says who is signed in and where: the initials and the gateway host come from `lib/identity.ts`,
the one rule the top bar uses too, and the connection dot's tone from `connectionTone.ts` (green
for an open socket, pulsing amber while it connects or reconnects, grey otherwise; a browser the
gateway refuses is signed out, so the ruling's red never arises here). It opens the Account
section (`AccountSection.tsx`), and on a narrow screen it is also the list's first row, leading
there. Under it `AccountGroup.tsx` draws the rows that account has, and they are independent
because the gateway's own rules are. The **Sign-in** group holds how the account signs in and
nothing else: **Change password** (a modal asking the current password and the new one; `401`
reads "That is not your current password."), which appears for every account except the built-in
`admin`, whose password is the gateway's `RC_PASSWORD` and which `POST /api/password` refuses by
username, so `admin` has no Sign-in group. The group after it has no caption: **Users** for
the admin role, so a second account created with the admin role gets the password and Users both,
and **Sign out**, which asks first (`ConfirmDialog`), with the row's own sentence as the dialog's
body. Change password is in this one place in Settings. Every row is `SettingsRow`, `SettingsActionRow` or, in the list of
sections, `SettingsLinkRow` (`SettingsRow.tsx`): a title, one sentence, the control at the
trailing edge, no hairline; a state — push blocked or unsupported, no polish model, no
transcription, a refused preference — replaces the sentence and disables the control rather than
adding an element.

**Signing out empties the tab.** `signOut` in `src/stores/signOut.ts` is the one place that knows
the list: it closes the socket, puts the connection store back to what no `hello` has confirmed
(`stt`, `polish`, the gateway version and the protocol number included, so the composer never
offers a capability this account has not been told about), and calls `reset()` on every store that
holds something of an account's — chat, drafts, outbox, answers, commands, sessions, the
conversation in front (A47), devices, users — and clears the app icon's badge, which counted that
account's sessions (A47). `App` calls it both for the Sign out button and for a `4401`/`4403` close. Before this, all
of it stayed in memory until the page was reloaded, including the value typed into a question field
whose own placeholder says it is not stored; on a shared browser the next person had it. The
device and session lists go with the rest, so the landing rule waits for the new account's `hello`
instead of deciding from the previous account's list.

**`/users`** is `src/features/users/`, gated on the role in the auth store: a member who types the
address is sent to `/sessions` before anything is fetched. The registration switch sits at the top
and answers the tap before the `PATCH /api/registration` lands, going back if the gateway refuses
it. Each row carries the username, `role · state`, the device count and the last sign-in as a
relative time or "never"; the `admin` row is given no menu, because none of its three actions is
allowed. Delete names what goes with the account ("…and its 2 devices"). Every dialog surfaces its
own refusal, read from `error.code` by `userErrorText` in `src/lib/accountErrors.ts`; `conflict`
means a taken username on `POST /api/users` and a refusal to touch `admin` everywhere else, so each
caller supplies that one sentence. The list is `src/stores/users.ts`: nothing pushes accounts over
the socket, so it is whatever the last `GET /api/users` said, and every write re-reads it.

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
  `key`: that is what remounts it, which is what ends a dictation with the session it was spoken
  for — `useVoice` tears the microphone and its sockets down on unmount, and the words it had
  already recognised are in that session's draft. Nothing typed for one session can reach another,
  and a question waiting in the session being opened never sees the words meant for the one being
  left. A refused send hands the words and the files back to the session they were meant for.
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
  `Modal`, `Drawer` and `ConfirmDialog` that focuses the first control, locks the page's scroll,
  listens for Escape and gives focus back on close — keeps the latest `onClose` in a ref and
  depends on `open` alone. A parent that re-renders with a new inline `onClose`, as every list page
  does on each session update, therefore neither moves focus nor ends an input method's
  composition, and Escape calls the latest callback. A dialog that wants focus somewhere later puts
  it there itself: the Add device modal moves it to the one-liner's Copy when a code arrives, a new
  one included. `tests/Modal.test.tsx` holds the effect and `tests/AddDeviceModal.test.tsx` the
  dialog.
- **Tab stays in a dialog** (`src/components/keepTabIn.ts`, from the same effect). The browser would
  go on from its last control to its own bar, and back from its first to the page behind. An unseen
  stop on either side of the panel passes the focus on to the panel's other end. In between the
  order is the browser's, so a long text has its turn, for the arrow keys. A list opened in the
  dialog comes after its last control, the dialog has the focus itself while nothing in it can be
  pressed, and Tab from the browser's bar comes into the dialog. `tests/Modal.test.tsx` holds it.
- **Escape closes the top overlay alone.** Dialogs, drawers and popovers share one stack
  (`useEscapeLayer`, `src/components/escapeLayer.ts`), so Escape in a list open in the New session
  drawer closes the list, gives focus back to its trigger and keeps the drawer and what was chosen
  in it; the next Escape closes the drawer.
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
- **A dictation ends when the composer stops accepting one.** `useVoice` watches `enabled` and
  cancels a run already in flight, so a device going offline or a terminal taking the session back
  closes the microphone instead of streaming audio to the gateway for the life of the tab. The
  words already recognised stay in the field. `SttSocket.start()` has a five-second connect
  timeout, and `cancel()` rejects a connect still waiting, so a gateway that accepts the TCP
  connection and then says nothing cannot leave the composer in `starting` with Done disabled.
- **The attachment cap is enforced where the list is written.** Two attach operations can be in
  flight at once — a pasted batch, then the file dialog before the paste has finished encoding —
  and each computes its budget from the count it started with, so the store's `addAttachments`
  applies `MAX_ATTACHMENTS` itself and reports what it had to drop. What the second batch has to
  say is added to what the first said rather than replacing it.

- **Where an open lands** is `src/layout/Landing.tsx`, the element behind `/` and behind the `*`
  fallback. It waits for the devices store's `loaded` — the socket's `hello` snapshot calls
  `replaceAll`, which sets it — drawing the same `boot` placeholder `App` draws while the session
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
  active rows, its own Archive and whether that Archive is open. Both the Sessions page and the
  chat sidebar render its result, so the two lists cannot drift (the sidebar passes no status, as
  the filter's bullet below says); `tests/sessionLayout.test.ts` owns the rule. `docs/DESIGN.md`
  states it in full.
- **A session with no title still has a name.** `sessionTitle` in `src/strings.ts` turns an empty
  or blank `title` into "Untitled session", and the session row, the chat header, the chat sidebar
  and the search text `selectSessionLayout` matches on all read it, so an unnamed thread never
  draws a blank line above its meta and is still found by those words.
- **Collapse state** is two arrays of device ids in the settings store, `collapsedDevices` and
  `archiveExpanded`, persisted with the rest of the preferences under the signed-in account's key. Device groups
  are open by default, Archives shut. A non-empty search overrides both, and so does a status other
  than All states — either opens every device group and every Archive holding a match, without
  writing either array, and clearing the query or choosing All states hands the list back to what
  was stored. While either is on, the headers of those groups take no click: the group is open on
  screen whatever the click would store, so it would only flip the stored choice behind the user's
  back. `selectSessionLayout` says so with `DeviceGroup.revealing`, the page and the sidebar pass it
  on as `locked` to `DeviceGroupHeader` and `ArchiveGroupHeader`, and a locked header carries
  `aria-disabled="true"` and is drawn without the pointer and the hover ink, nothing else changed.
  There is no global "show archived" toggle: it only ever
  toggled the hand-archived sessions, which the collapsed Archive already hid, so pressing it
  changed nothing on screen. The row's one action is **Close** (A39, `docs/DESIGN.md` § "Close,
  then the Archive"): on a `remote` row that is not archived, a circled cross that sends
  `session.archive {archived: true}` — after a `ConfirmDialog` when the row's dot tone is
  `working`, at once otherwise — and the device answers with the session closed, stopped and
  unowned, which is what puts the row in the Archive marked "Archived". A row a terminal holds
  carries it too when the device can quit its agent there (A61, § "Closing a session a terminal
  holds"). The store's `close` is the only caller of the frame; nothing else archives or
  unarchives from the browser.
- **The agent filter** is `agentFilter` in the sessions store rather than in a page, so the Sessions
  page and the chat sidebar always show the same slice. It is not persisted, and its options come
  from `selectAgents`, the agents the loaded sessions actually run. A25 turned it from a segmented
  control into a menu beside the device one: an "All" segment plus one per agent was 27 px wider
  than a 400 px viewport, and a menu holds any number of agents at any width. With a filter on, the
  button shows that agent's logo and name.
- **The status filter** is `statusFilter` in the same store, beside `agentFilter` and for the same
  reason: the choice outlives the page, so going into a conversation and coming back keeps it. It is
  not persisted either. Unlike the agent filter the chat sidebar does not read it: a conversation
  changes status under the reader's eyes, and a filtered sidebar would drop the row of the
  conversation that is open. Its rule, its mapping and its empty state are § "Filtering by status".
- **Five agents, each drawn as its own mark** (A25, A26, A64). `agentLabels` in `src/strings.ts`
  names Claude Code, Codex, Grok Build, pi and Antigravity, the same in both languages, and an id it
  does not know is drawn as itself. The mark
  beside or instead of a name is `src/components/AgentLogo.tsx`: one inline `<svg>` per agent with
  the vendor's published vector (Claude's from Simple Icons, OpenAI's knot from Simple Icons 15.0.0,
  which 16.0.0 removed, the Grok mark from LobeHub's icon set, pi's from pi.dev, and Antigravity's
  from antigravity.google/press, Google's arch in a viewBox cut square to its width),
  `fill="currentColor"` and no colour of its own, in a box one em square sitting on the cap height
  of its line, so a logo is the size of the text it stands beside and inherits its ink. An agent
  with no vector falls back to the first letter of its id in the same box, which is what Cursor now
  gets (A26 withdrew it).
  The component is used in the new-session form's agent control, where the
  logo stands alone because the names do not fit side by side and the line under the row names the
  one that is chosen, in the agent filter's rows and its button, on the session-row chip and in a
  device row's agent list; every segment still carries its agent's name as its accessible name and
  its tooltip. Everything else reads the agent's own lists and draws nothing for an empty one: no
  permission picker in the composer and no permission row in the form for an agent whose
  `permission_modes` is empty, no effort slider and no effort word beside the model for one whose
  `efforts` is empty, so its model card reads the model alone. No shipped agent is empty since A26
  gave pi the three modes its extension enforces, so `tests/agents.test.tsx` holds those branches
  with an agent of its own that lists neither. Agent chips share one quiet tint — the logo and the
  name tell them apart, never a colour per vendor.
- **Popovers and menus** render in a portal on `document.body` and are placed against the viewport,
  flipping to the other side when the one asked for cannot hold the panel and clamping to the
  window's edges. Anchoring them to the trigger instead let a rounded list surface or a scrolling
  pane clip them. The geometry is pure and tested in `src/components/popoverPlacement.ts`; the
  layout effect that applies it, follows an ancestor's scroll and closes on an outside click lives
  in `src/components/Popover.tsx`. Being a portal also makes the panel a sibling of any open modal
  or drawer overlay rather than a descendant, so it takes the top of the layering scale in
  `tokens.css` — `--z-sticky` 20, `--z-overlay` 60, `--z-popover` 100. With the panel below the
  overlay the device picker inside the New session drawer opened behind the drawer and looked dead.
  The drawer's own outside-click check compares the event target with the overlay element, so a
  click inside the portalled panel never closes it.
- **A picker reads its choice.** A `Menu` trigger, and the model card's, is named for what it is
  and then what it is set to (`strings.a11y.choice`): "Device, mac-studio-office, online", "Filter
  by status, Waiting", 设备：mac-studio-office，在线. Its list is a `listbox` whose rows read their
  own words and mark the chosen one `aria-selected`, an "All" or Standard row included.
- **The model card** (A21) is one chip in the composer row reading "<model> <effort>", with a small
  lightning before it while `session.speed` is set. It opens a popover above the composer holding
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
    accent colour with one 6 px dot at every stop, and the thumb is a 24 px white disc. The native
    `<input type="range">` is kept for the interaction and the keyboard and drawn transparent on top
    of it, which every engine needs told separately (`::-webkit-slider-runnable-track`,
    `::-moz-range-track` and `::-moz-range-progress`). The fill and the dots live in a layer inset
    by 12 px, half a thumb, because that is the span the thumb's centre travels; `--fill` is the
    percentage across it. The lowest stop draws no fill at all — its rounded cap would be the only
    thing visible, peeking out around the white thumb.
  - **A width that never changes.** `SizedBox` in `src/features/chat/SizedBox.tsx` puts the visible
    label and every `models × efforts` pair (`labelPairs` in `modelLabels.ts`) in one grid cell, the
    alternatives `visibility: hidden` and `aria-hidden`, so the box takes the widest of them. The
    chip and the card's name row both use it, with the ghosts drawn exactly as the visible label is
    — including the lightning whenever the agent lists tiers — so nothing beside them moves while a
    level or a model is chosen. Measured, never guessed: a number would go stale the moment an agent
    renamed a model.
  The slider's accessible name is "Effort" and its `aria-valuetext` is the word, which a screen
  reader announces as "Effort, Extra high"; the toggle names itself "Speed, Fast" or "Speed,
  Standard". An agent with no efforts draws no slider, one with no tiers draws no toggle, and the
  permission-mode picker follows the card in the row. On a session a terminal holds (A17) the same
  chip is drawn as a static value with the tier appended to its label, and it opens nothing.
- **Every change made from the card is drawn at once.** `ChatPage`'s `onSetOption` applies the patch
  to the stored session before `session.set` leaves (`applyOptions` in
  `src/features/chat/sessionOptions.ts`), so the lightning fills, the word changes and the model
  name switches on the click. The reply replaces it; a refusal puts the previous session back and
  shows the error — unless something newer has already replaced what was written, which is a
  `session.updated` that arrived in between or the reply itself. The check compares the store's
  current object identity against the one that was written, not its fields, because the patch and
  the update can carry the same value.
- **Devices update themselves; a person only retries** (A22, A36). Every row carries Rename and
  Revoke, and **Retry update** only while `update_state` is `failed`. `updateNotice` in
  `src/stores/devices.ts` is the one rule for what the row says about the client: "Updating…" while
  `update_state` is `updating`, "Update failed · <message>" for `failed`, nothing otherwise — the
  gateway asks devices to update on its own, so the app never says "Update available" and never
  shows a version. The confirmation still names what Retry would install ("Update <name> to
  <version>? Its service restarts; sessions it drives are stopped."), from `config.client.version`
  read once on boot with the rest of `/api/config`; a gateway too old to name the version of its
  wheel leaves `client.version` out and the confirmation falls back to "…to the gateway's client?".
  Retry confirms first,
  then sends `device.update {device_id, build}` with the gateway's build, never the row's. It is
  disabled with a title saying why while the device is offline, while an update is in flight, when
  the builds already match and when the gateway serves no wheel at all. A refusal the device sends
  back — a running session, a client installed from source — is not an `update_state`, so it is kept
  per device in the store's `updateErrors` and drawn in the same place until the gateway sends that
  device again.
- **Add device asks nothing it does not need.** The modal has no macOS / Linux picker: the installer
  tells the two apart itself with `uname`, so the command is the same on both. The gateway still
  hands out `install.macos` and `install.linux` — the same string today — so a platform whose command
  really differs can be added without a wire change, and `installCommand` in
  `src/features/devices/AddDeviceModal.tsx` is the one place that picks a key.
- **Pairing has two ways in** (A23). The Add device modal mints a code as before and now carries a
  second block, "From your phone", with the one-liner the scan flow uses: the host asks the gateway
  for a claim token and prints it as a QR code encoding `<origin>/pair#<token>`. `/pair` claims that
  token with `POST /api/pairing/requests/{token}/claim` and then shows the handshake the modal
  shows, because the gateway mints the host an ordinary pairing code and `pairing.progress` follows
  it. Claiming spends the token, so `PairPage` claims once per token rather than once per mount — an
  effect that ran twice would answer its own first request with "This code was already used." Signed
  out, the login screen keeps the whole path including the fragment, since the token lives there;
  `rememberedDestination` accepts only a path inside the app.
- **Reconnect** backs off exponentially to 5 s, replies to `ping`, and treats 60 s of silence as a
  half-open socket. After a `1012` close — the gateway announcing a restart — it asks again every
  second, spread by 15 %, for 30 s before the usual backoff takes over, and a `hello` ends that
  window. Subscriptions are re-issued with the latest `since_seq`.
- **Close codes** 4401 and 4403 end the session and return to login; 1012 is the restart schedule
  above; every other code reconnects with the backoff.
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
  state-only events (`foldChat`, `foldSession`) and `chatSync.ts` what a subscribe still owes, how a
  page is folded in and when the rows start again.
- **A conversation that cannot be read says so.** `ChatSession.historyLoaded` is true once the
  newest page was read, and `error` holds the sentence for the subscribe, the newest page or a
  repair that failed (an older page that fails stays silent: scrolling up asks again). `Timeline`
  shows nothing while a first read is pending, `HistoryNotice` — the sentence and a Retry — after
  the last row when one failed, and "No messages yet" only once a read succeeded and found none and
  no repair is under way (`ChatSession.repairing`).
  `useChat.retry` subscribes afresh, which reads the newest page if none was read and repairs what
  is missing, whether live rows arrived first or not; a conversation that was read and has no rows
  owes the device nothing, so the next subscribe that works clears its failure. `useHistoryRetry`
  calls it by itself when the device comes online and, while it is online, after 2, 4, 8, 15 and
  15 s, with a schedule of its own for each conversation. `ChatSession.generation` counts the times
  the rows were started again, and a page of older history that was asked for earlier rows is
  dropped when it answers.
- **A tab older than the server keeps standing.** The gateway answers 404 for a missing `/assets/`
  file, and `vite:preloadError` marks the tab (`stores/staleBuild.ts`) when its payload is a failure
  to load a chunk, not a module that threw while it ran. Every lazy part sits in a
  `ChunkBoundary`, which draws it as `failed` — Markdown as plain text, a page as the blank canvas —
  and `StaleBuildNotice` floats a reload sentence with a Reload button over the page. Nothing reloads by itself, because drafts live in memory only.
- **Sending** is always `mode: "auto"`; the device decides between send, steer and queue, and the
  button label follows that decision. "Interrupt & send" is a separate, explicit action. The one
  exception is an edited queued message, which goes back with `mode: "queue"` (A43, below).
- **A send shows up immediately** (amendment A12). The app mints the `session.send` request id, and
  the device echoes it as the `user_message` block id, so the composer clears and the bubble is in
  the timeline in the same tick as the click — no waiting for the round trip. It renders dimmed with
  a quiet "Sending…" chip until the device's event replaces it under the ordinary replacement rule,
  so nothing moves and nothing is duplicated. The pending rows live in `timeline.optimistic`, apart
  from the device's blocks: they carry no `seq`, never move the replay cursor, always sort last, and
  survive a resync. `accepted: "queued"` takes the row away again, because the Up next list stands
  for the message until the device dequeues it under that id and it lands as an ordinary block; a
  refusal the gateway is certain about also takes the row away, and hands the
  draft back if nothing was typed since; a minute with no device event turns the chip into
  "Delivery unconfirmed". A device that still mints its own block id is reconciled by `text` and
  `source: "remote"` instead, one row per event, and only against a live event numbered after the
  send (`afterSeq`, the timeline's `lastSeq` when the row was added): a page of history can hold an
  older message with the same words, so a page matches by id alone.
- **While a question is pending the button reads Answer** (A20). The composer finds the pending
  `question` block with `selectPendingQuestion`, the status line stays "Waiting for your answer",
  and submitting sends `session.answer` rather than `session.send`: the draft becomes the free-text
  answer of the first question with no option selected, beside whatever the card holds for the
  others. Nothing is queued behind a question and no optimistic row is drawn, because an answer is
  not a message. The card's own working state lives in `src/stores/answers.ts`, keyed by
  `request_id`, so the card and the composer submit the same thing; the rules are pure in
  `src/features/chat/answering.ts`. Answer is disabled when the draft has nowhere to go — the first
  unanswered question refuses free text, or every question is already answered on the card, which is
  submitted from the card.
- **Uncertain delivery** is never resent automatically. The composer offers a Retry that reuses the
  original request id.
- **The composer is gated on `control`**, never on `state`.
- **The field fits what it shows** (`src/features/chat/fieldFit.ts`). `fitField` sizes the
  composer's textarea to its words, and while it has none to its placeholder, up to 220 px, past
  which it scrolls inside. Browsers disagree on whether a placeholder counts in `scrollHeight`, so
  the placeholder is measured as the words of a twin textarea — the field's class, its computed
  width, `overflow: hidden` — put beside the field for the measurement and removed at once.
  `Composer` fits the field in a layout effect whenever its words or its placeholder change, and
  `useRefitOnResize` fits it again when its width changes: a `ResizeObserver` notices, and the fit
  runs on the next animation frame, because resizing the field inside the observer's own callback
  is a resize loop. The field used to be measured only when its words changed, so a placeholder or a
  width that changed after the first render — "Device is offline" until the device's state is
  known, for instance, and then "Message will be queued…" — kept the earlier one-line height, and at
  390 px the field showed only "Message will be".
  `.composer-input` also has `min-width: 0`: the field may shrink below a textarea's twenty columns,
  so the controls beside it stay inside the composer at 320 px. `tests/composer-placeholder.test.tsx`
  drives it on a simulated layout.
- **A session's status dot** is toned by `dotTone(state, control, online)` in
  `src/components/dotTone.ts`, never by the state alone: a finished turn on a live session and a
  session whose CLI exited both report `idle`. The five tones and when each applies are the table in
  `docs/DESIGN.md`; `tests/dotTone.test.ts` walks all of it. The looks are five rules in
  `src/components/ui.css`: `working` is a green, `waiting` an amber that pulses, `live` a still
  amber, `off` grey and `failed` red — green says the agent is working and needs nobody, amber says
  there is something for you. Two things move. `waiting` pulses, so the one state that needs the
  person asks for a glance. A working session breathes, so a running one is easy to find in a list:
  `StatusDot` adds the modifier `.breathes` when the tone is `working`, and the chat status line puts
  it on its dot while a turn runs (`dot running breathes`, where that dot used to pulse).
  `.dot.breathes` dims the dot from 1 to 0.7 and back while its `::after` — a disc of the same green,
  out of the flow so it never moves the line — swells to 2.2 times the dot's width at 0.30 opacity
  and fades again, once in 1.8 s on `ease-in-out` (`rc-breathe-core` and `rc-breathe-glow`). Only
  opacity and transform move, so the compositor runs it and a long list of running rows costs
  nothing in JavaScript: there is no timer and no per-row state. Under `prefers-reduced-motion`
  every animation stops; the amber alone still says what it says, and the breathing dot keeps its
  glow held at rest (scale 1.8, opacity 0.22), so a working session still looks unlike a dot that
  is merely green. The same green marks things that are not a session at work, and none of them
  breathes: the legend's key to the colours, the connection dot beside the host in Settings, a
  running tool's marker (`dot running pulse`), the pairing progress and `OnlineDot`.
  `tests/StatusDot.test.tsx` reads those rules and the class each tone renders. The tooltip names
  the tone, so `live` reads "Done". `OnlineDot`, the device's own dot, is not part of the table: it
  is green when the device is online, a grey ring when it is not, and pulses only while the device
  updates itself.
- **`control: "shared"`** (amendments A10 and A11) is a live terminal session the device is
  attached to. It behaves like `remote`: the composer, the queue and approvals all work. What the
  attachment cannot carry is hidden rather than disabled, and "Take over" never appears, because
  there is nothing to take over. Three optional agent booleans say what it carries —
  `shared_interrupt`, `shared_settings` and `shared_attachments` — each defaulting to false.
- **Long output folds** beyond 20 lines, and `output_truncated` adds "Open full output", which
  fetches the untruncated block. History arrives brief (A60, § "Opening a conversation"), so a
  tool row can hold no output or patch at all; opening it fetches the block.
- **Reading position** holds: the timeline auto-follows until you scroll away, then counts new
  blocks behind a "Back to latest" button, centred at the foot of the transcript above the composer
  and widening into a capsule around that centre when it carries a count. One click lands at the
  very end of the transcript and the button leaves. The button never lies over a request that waits
  for an answer: while any part of a pending card's controls — an approval's buttons, a plan's
  choices or its feedback field, a question's options, its free-text field and Submit — is inside
  the transcript's visible area, it is not drawn, and once they have all left it comes back under
  the same rules, with the count of what arrived meanwhile, which goes on counting while it is
  hidden. Each card puts `usePendingControl`'s ref on those controls while its `status` is
  `pending`, and `usePendingControls` (`src/features/chat/pendingControls.ts`) watches them with an
  `IntersectionObserver` rooted at the timeline's scroller, so what is on screen comes from layout;
  a sighting the observer queued for a control that has gone is dropped. An answered or expired card
  is not watched, and a browser without `IntersectionObserver` keeps the button to its other rules.
  `controlsOnScreen` and `showsBackToLatest` are pure (`tests/pendingControls.test.ts`), and
  `tests/back-to-latest-pending.test.tsx` drives the timeline with a fake observer. Where a
  conversation opens is § "Opening a conversation".
- **Failed actions** surface in a dismissible banner above the composer rather than failing silently.

## Opening a conversation

Opening a conversation — from a list, a notification, a link, or another conversation in the
sidebar — is quick and lands where the person left off, not at the bottom of a long transcript
(`docs/DESIGN.md` § "Reading position").

- **Brief pages (A60).** Every `session.history` the transcript sends — the newest page, an older
  page, a hole or a resync being repaired — carries `brief: true` (`historyPage` in
  `src/stores/chat.ts`). A device that knows A60 cuts each `tool_call` in the page: `input` to
  1 KiB with `input_truncated`, no `output` with `output_truncated`, no `diff.patch` with
  `patch_truncated`, the path and the counts kept. `ToolRow` can be opened on such a row, and
  opening a finished one whose content was cut (`isCut` in `blocks/toolCut.ts`) fetches the whole
  block once with `session.block`, the way "Open full output" does. Where the page left the output
  or the patch out, "Loading…" stands in its place while the block is fetched, and "Open full
  output" stands there if the fetch failed (the banner says why). `replaceBlock` marks the item `full`, so the row asks nothing more; a later event for
  the block is a new copy without the mark. A running row is not fetched: its next event brings the
  output. A device from before A60 ignores the field and sends the page in full, which the rows draw
  as they always did.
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
- **How it is placed.** `useScrollFollow` takes the opening: the row's top goes 12 px under the top
  of the transcript; when the rows from it to the end fit, the transcript sits at the bottom and
  follows as before; otherwise following is off and "Back to latest" carries the count as usual,
  giving way while a pending card's controls are on screen (§ "Behaviour worth knowing").
  It places the opening again on every change to the rows and on a `ResizeObserver` callback —
  Markdown arriving lazily changes the height of rows above it — until the reader scrolls (a wheel,
  a swipe, the scroll keys, the scroll bar), touches or clicks the transcript, presses "Back to
  latest", or 2 s after it was first placed (`SETTLE_MS`). Rows on screen when it was placed are
  not counted as missed. Older history pages in at the top only once the reader has scrolled
  themselves, so an opening near the top asks for nothing. Each row sits in a `.timeline-row`
  wrapper with `display: contents` that names its key and its `seq`; the `.tool + .tool` border
  rule has a twin across two wrappers.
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
  `tests/tool-brief.test.tsx` the brief tool row and `tests/mock-brief.test.ts` the mock's pages.

## Shared terminal sessions

A session whose `control` is `shared` is driven by a live CLI the device is attached to, so the app
can inject prompts and answer permission prompts without killing the process. A Claude terminal is
attached through the channel shim; a bare `codex` TUI is attached through the shared app-server
daemon, which carries far more.

A control the attachment cannot drive is **hidden, not disabled with a reason**. Nothing above the
composer repeats what the header already says, so an attached session carries no bar of its own: the
status line is left to a running turn's steer or queue notice, "Controlled by the terminal · take
over to send" and "Device offline".

| Surface | Behaviour |
| --- | --- |
| Composer | Enabled, exactly as for `remote`. Send label and queue are unchanged |
| Take over | Never shown. The device is already attached |
| Stop | Shown only when the agent lists the `interrupt` capability **and** the device reports `shared_interrupt`. A Claude channel reports it since A42, because the device types Escape into the terminal; where it is false, Stop and "Interrupt & send" both disappear |
| Model / permission mode / effort | Shown when the agent reports `shared_settings`; otherwise not rendered at all, and nothing explains their absence. The title is always editable |
| Attachments | Shown when the agent reports `shared_attachments`; otherwise the button and its file input are not rendered, and pasted files are ignored quietly |
| Attached bar | None. The header's "terminal · attached" is the only place the attachment is named |
| Status label | "terminal · attached" in the sidebar and the Sessions list; the dot tones `shared` exactly like `remote` |
| Approvals | Whatever `options` the block carries. A Claude relay sends Allow and Deny; the Codex daemon sends up to four decisions |
| Questions | Answerable, exactly as for `remote` (A20). The composer's button reads Answer while one is pending, and a question the terminal answered first reads "Answered in the terminal" |

The three booleans are independent and read straight off `AgentInfo`, so no surface needs
agent-specific logic:

| Agent | `attach` | `shared_interrupt` | `shared_settings` | `shared_attachments` |
| --- | --- | --- | --- | --- |
| Claude, through the channel shim | `channel` | true (A42) | true, `model` and `effort` only (A40) | true (A49) |
| Codex, through the app-server daemon | `daemon` | true | true | true |

Sending uses the protocol's own modes. On a running shared session `auto` steers when the agent
lists `steer` or reports `shared_steer` (A51: the device hands the message to a running Claude
turn at its next batch of tool calls) and is held otherwise, `queue` is always held, and
`interrupt` ends the terminal turn and starts a new one, so "Interrupt & send" needs the same
`shared_interrupt` as Stop. The composer then says "Message will steer the turn…" with a "Send"
button when the session can steer, and "Message will be queued…" with a "Queue" button when it
cannot, matching the status line either way. `canSteer` in `attach.ts` is the one rule both read;
`shared_steer` counts only on a `shared` session, so a Claude session the device started still
queues.

Control changes arrive as a `meta` event carrying `control`, with a `status` event only when the
session state moves as well, so the app never infers the owner from a status change. The transitions
are `terminal → shared` when the attachment registers, `shared → terminal` when it drops, and
`shared → none` when the CLI exits.

### Approvals answered elsewhere

Both sides of a shared session see the same permission request, and whoever answers first wins. When
the terminal answered, the block resolves with the reserved decision `{option_id: "elsewhere", by:
"terminal"}`, which matches none of the offered options on purpose. The card then reads "Answered in
the terminal" rather than falling back to the raw option id. Every other resolved card still names
the option and who decided it.

### Questions answered elsewhere

A question an attached Claude Code session asks exists twice at the same moment: as the CLI's own
dialog in the terminal, and as a card here (A20). Either can answer it and the first one wins. The
card is answerable on a `shared` session exactly as on a driven one, and a question the terminal
answered first resolves with `by: "terminal"`, which the card reads as "Answered in the terminal" —
the same wording an approval answered there uses. A resolved card shows what was answered: the
options that were picked, and the free text that was typed, unless the question was `secret`. An
answer that arrives after the question ended is refused with `not_found`; it puts up no banner,
since the card already says how the question ended, while every other refusal of an answer is
reported as before (`tests/answer-refused.test.tsx`).

### A held message is a queue entry

A message sent into a shared session while its terminal turn is running is not a block at all
(A19). The device holds it, answers `accepted: "queued"`, and publishes a `queue` event naming it,
so the row from sending moves into "Up next" the way any queued message does. The `user_message`
appears only when the CLI takes it, with a `first_seq` after the output of the turn it waited for —
where the terminal draws it too. One `delivery` state is left on a bubble: "will be re-sent", for a
message the CLI read as mid-turn data. The device replaces the block under its original `block_id`
once the message lands, and the chip disappears.

A `terminal` session whose agent reports `attach` adds one secondary line under "Controlled by the
terminal", saying why this session cannot be driven from here:

| `attach` | `attach_ready` | Hint |
| --- | --- | --- |
| `channel` | `false` | "Start claude through the SideCode shim to control it from here" |
| `daemon` | `false` | "Run rc-client codex setup on the device to attach its Codex sessions" |
| either | `true` | "This terminal session was started without the attachment; restart it to control it from here" |

The "Take over" button beside the hint follows the agent's `takeover` capability, in the composer
bar and in the status line alike, and so do the words. The disabled field says only "Controlled by
the terminal", whatever the agent is; the status line adds " · take over to send" where the button
is, and stops at "Controlled by the terminal" where there is nothing to press. Grok Build and Codex
advertise no `takeover`.

The one line under the hint is worded per `attach` (`src/features/chat/attach.ts`): the shim for
`channel`, `rc-client codex setup` for `daemon`, `rc-client pi setup` for `extension`, and for
`leader` (A28) "Run rc-client grok setup on the device, then restart Grok to attach its sessions";
with `attach_ready` true every kind says the CLI was started without the attachment and must be
restarted. A shared Grok session needs nothing of its own: `shared_interrupt` shows Stop,
`shared_settings` the pickers, and `shared_attachments` the attachment button (A49).

### Settings the device can type (A40)

`shared_settings` used to be all or nothing, and for Claude it was nothing: the model card and the
permission chip on a shared Claude session were A17 values. Since A40 the device types `/model`,
`/effort` and `/compact` into the pseudo-terminal its shim owns, and `AgentInfo.shared_settings_keys`
names what it can type — `["model", "effort"]` for Claude. `canSetShared(agent, key)` in
`src/features/chat/attach.ts` is therefore per key: absent keys mean all four, `shared_settings`
false means none. The composer draws each setting one way or the other — the model card is live
when any of model, effort or speed is settable and decides row by row inside; the permission mode
stays the read-only chip — so nothing on the row fails when tapped. A change on a shared session is
drawn only once the device replies: the terminal has to confirm it, and the reply's `Session` is
what it now runs; `remote` sessions keep the optimistic drawing (A21). A `conflict` from
`session.set` or `session.command` is shown in the device's own words (`refusalText` in
`src/lib/errors.ts`), because only the device knows whether a turn was running or someone was
typing. The mock types too (`mock/typing.ts`): a change lands 1.5 s later, is refused with "the
terminal is busy; try again in a moment" while the session's scripted turn runs, and `/compact` is
listed, echoed and followed by a compaction notice.

### Stop on a shared Claude session (A42)

`canInterruptShared` needed no change: Claude's agent object now reports `shared_interrupt` (the
device types Escape into the pseudo-terminal, A42), so Stop appears in the header of a shared
Claude session exactly as on a shared Codex one. What changed is the refusal: a `conflict` from
Stop — "answer the prompt first" while an approval or a question is on screen — is shown in the
device's words through `refusalText`, because the canned sentence about taking the session over
names an action a shared session does not offer. The mock ends the scripted turn as `interrupted`,
refuses while its prompt is up and returns `{}` when idle (`mock/typing.ts` `promptOnScreen`).

## Up next and editing a queued message (A43)

The ruling is `docs/DESIGN.md` § "Up next"; this is where it lives. The composer draws no queue
rows. `src/features/chat/UpNext.tsx` puts one chip, "Up next · N", first in the control row (A44)
while the device's `queue` snapshot holds anything, and its popover lists the entries in snapshot
order: one line each with the full text in the tooltip, a paperclip and the count for an entry with
`attachments`, and an × that sends `session.queue_remove`. A `not_found` there puts "That message
has already been sent." in the banner above the composer — the sentence an edit shows under the
field, both from `queueRemoveText` in `src/lib/errors.ts` — never "Not found.". Tapping a row edits
it; an entry with files, a composer that cannot send (terminal-controlled, device offline) and a
field that is already editing one — one edit at a time — draw the row as plain text, so only the ×
acts.

The edit is part of the session's draft (`src/stores/drafts.ts` `editing`: the entry's `ts`, its
original words, the draft set aside, and whether the words are on their way back), so it survives a
switch to another conversation like the words do. `src/features/chat/useQueuedEdit.ts` runs the two
round trips. It sends `session.queue_remove` first and begins the edit only when that succeeds: the
field's words and files go aside, the entry's words come in with the caret after them, and a
`not_found` answer instead puts "That message has already been sent." on the composer's error line.
While editing, a strip over the field reads "Editing a queued message" with Cancel; the `/` panel
does not open and a pending question waits rather than taking the field. Send — Queue while a turn
runs, even for a steering agent, and the status line says queued to match — and Cancel, with the
original words, are `session.send {mode: "queue", queue_ts}` through `useChat.send`; the ⋯ menu's
Interrupt & send goes without `queue_ts`. The field keeps the words until the gateway answers, with
the slot's spinner and a read-only field meanwhile, so nothing goes twice: accepted or uncertain, the
edit ends and the aside comes back; refused, the words stay, the edit goes on, and the error shows
as for any send. `queue_ts` is kept on the outbox entry, so a Retry of an uncertain put-back sends it
again.

## Slash commands (A27)

Typing `/` into the composer of a session whose agent carries capability `commands` opens the same
list a terminal opens, above the field. Codex, Grok Build and pi carry it; Claude never does, and on
a Claude session `/` is an ordinary character with nothing to explain it.

**The list.** `src/stores/commands.ts` keeps one entry per `session_id`: the commands, when they
arrived, and whether a request is out. `ChatPage` calls `open()` when the conversation opens and
`refresh()` on the keystroke that opens the panel; `refresh` asks the device again only when the
last answer is older than `COMMANDS_TTL_MS` (60 s), was empty, or never came — the rule
`PROTOCOL.md` §6.3 states. A refusal is stored as an empty list rather than raised: the panel simply
does not appear, the way it does not for an agent without the capability, and the stamp keeps the
next keystroke from asking again at once. Nothing is ever asked for an agent without the capability,
so the gateway never answers `unsupported` on our account.

**Reading the draft** is `src/features/chat/commands.ts`, four pure functions the panel, the send
routing and the tests all share. `commandQuery` is the partial name while the draft is a slash and
nothing else — `/`, `/com`, `/skill:pdf` — and null the moment a space follows, which is what closes
the panel. `matchCommand` reads a complete first word and its argument, and returns null for a name
the session does not offer, so `/nonesuch do the thing` is sent as text exactly as a terminal treats
an unknown slash. `filterCommands` is a prefix of the name in the device's own order, and
`commandSections` groups the rows only when the agent distinguishes more than one group: Codex has
one source and draws no headers, pi draws Built-in, Prompts, Skills and Extensions.

**The panel** is `src/features/chat/CommandMenu.tsx` with its own stylesheet. It is not a popover —
nothing opened it, a keystroke did — so it is drawn in the composer's own flow, anchored to the
field's wrapper and never moving the field down. One row per command: `/name` in the monospace face,
the description after it, the argument placeholder at the trailing edge in the tertiary colour.
Eight rows, then it scrolls. The field keeps focus throughout: the list is a `listbox` the field
points at with `aria-controls` and `aria-activedescendant`, and a mouse press on a row is
`preventDefault`ed so the caret never leaves. ↑/↓ move the highlight and wrap, Tab and Enter take
the highlighted row, Esc puts the panel away until the next keystroke, and a click takes a row.
Taking a row writes `/name ` when the command takes an argument and `/name` when it does not, so the
second Enter runs it — the terminal's own second Enter. Once the first word is complete the panel
gives way to a one-line hint in the same place, naming the command and where its argument goes.

**Sending.** The composer's `submit` asks `matchCommand` first: a listed command becomes
`session.command {name, argument?}` through `useChat.runCommand`, and everything else stays
`session.send`. `runCommand` mints the request id, puts the row in the timeline under it before the
request leaves (A12, exactly as a message does), and marks it accepted when the gateway answers; a
refusal takes the row away again and the message reaches the composer's own error line under the
field, in the device's words. A command is never sent while a turn is running: the rows dim, the
panel grows the footer "Available when the turn finishes", and Send answers with that same sentence
inline rather than spending a round trip on a `conflict` it can predict.

**The output.** What a terminal would have printed comes back as a `tool_call` block whose `tool`
and `title` are the command itself. Two small rules follow: `selectView` in `src/stores/timeline.ts`
draws such a block at Simple as well as Detailed, because it answers what the person asked for
rather than being one of the agent's workings — otherwise `/usage` would run and show nothing — and
`ToolRow` prints the title only when it differs from the tool name, so the row reads `/usage` once.
A `compact` reports as a `notice`; a Grok command may answer nothing at all, and the composer never
waits for output.

**The mock** answers `session.commands` for its Codex, Grok Build and pi sessions from
`commandsFor()` in `mock/fixtures.ts` and nothing for Claude, and `commandScript()` in
`mock/script.ts` plays the echo and a plausible outcome: a `notice` for `/compact`, a `tool_call`
block for Codex's read-only commands, a short turn for the rest, and nothing but the echo for
Grok's `/context`, which renders in its own pager.

## A device row opens a terminal (A38)

Clicking a device row opens `/devices/:deviceId/terminal` when the device is online and
`Device.terminal` is true; otherwise the row stays put and says why in place ("This device is
offline." / "This device does not offer a terminal."). The row's menu reads Rename · Retry update
(only while failed) · Show quota · Revoke, and Show quota is the link to the device page
(`docs/DESIGN.md` § "A device has a page, and a device row opens a terminal").

`features/devices/TerminalPage.tsx` is the screen — a header with a back arrow, the device's name,
the status line (Connecting / Connected / Disconnected with Reconnect / Shell exited with New shell)
and **Close**, and xterm.js filling the rest — loaded lazily from `App.tsx` so the 336 KB emulator
stays out of the main bundle. `useTerminal.ts` joins the emulator to the session: on mount it fits
the terminal to its container and sends `terminal.open {cols, rows}`; `terminal.output` frames for
this terminal are base64-decoded (`lib/base64.ts`) and written, with `seq` watched for a gap;
keystrokes go out as `terminal.input`; a container resize is debounced into `terminal.resize`; a
lost socket shows Disconnected and, on reconnect, `terminal.attach` with the `terminal_id`
remembered per device in `sessionStorage` (`stores/terminal.ts`, cleared on sign-out), the
`scrollback` written before output resumes; `terminal.exited` shows the code and offers New shell;
Close, back or any route change sends `terminal.close`. `terminalTheme.ts` is the light ANSI
palette in the app's ink. `stores/connection.ts` dispatches the two push frames to the store.
Packages: `@xterm/xterm` 6.0.0 and `@xterm/addon-fit` 0.11.0, pinned. The mock's `mock/shell.ts` is
a fake shell — prompt, echo, `exit`, a 64 KiB ring, 16 ms coalescing, rising `seq` — and
`mock/server.ts` answers the five requests and detaches after a lost socket, so the page can be
driven; `dev-mac` offers a terminal in the fixtures and `dev-ci` does not. Tests cover the row's tap
rule and menu order, open with the fitted size, output written, input and resize sent, attach after
a reconnect with the scrollback first, close on unmount, and exited with New shell.

## The directory picker makes a folder (A37)

`features/sessions/DirectoryPicker.tsx` is the modal the New session drawer's Browse opens: the
path line, Up one level, the sub-directories with a branch mark on repositories, Cancel and Use
this directory. Beside the path line sits **New folder** (`docs/DESIGN.md` § "The three screens",
A37). Pressing it reveals `NewFolderRow.tsx`: one mono field (placeholder Folder name, autofocus,
Enter creates, Escape cancels the row and not the modal), Create and Cancel. Create sends
`device.mkdir {device_id, path: <the listing on screen>, name}`; the reply is a `DirsResult` of the
new, empty directory and becomes the listing on screen, so Use this directory picks it and the
drawer's working-directory field fills with the new path. A `conflict` shows "A folder with that
name already exists." under the field and keeps the name for editing; every other refusal —
`bad_request` for a slash or a leading dot, `not_found`, `forbidden` — shows the device's own
sentence the same way. The row owns no request and no state beyond its text, so a clash never
loses what was typed. The mock's directory tree moved to `mock/dirs.ts` so its `device.mkdir` can
make, clash and refuse like the device; `tests/DirectoryPicker.test.tsx` drives the row and
`tests/mock-dirs.test.ts` the tree.

## The session row

`features/sessions/SessionRow.tsx` draws what `docs/DESIGN.md` § "The session row" rules: three
lines, each a `.session-line` that puts one thing at the leading edge and one at the trailing edge.
The first is the title and the relative time. The second is the agent chip and, at the trailing
edge, the `StatusDot` with the session's **origin** — `sessionOriginLabel` in `src/strings.ts`:
"Terminal" for `origin: terminal`, "Remote launch" for `origin: remote`, `strings.labels.origin` —
in the secondary ink whatever the state (`docs/DESIGN.md` § "The session row says where it came
from"). The state is the dot's colour alone; "running", "idle", "terminal · attached" and "device
offline" are gone from the row, and a hand-archived row reads "Archived · <origin>". The chat
sidebar's rows follow the same rule: `SidebarItem.tsx` prints `basename · time` under every title
and leaves the state to the dot. On both lists a session the gateway marked carries the red dot of
A47 in the leading padding of its first line (§ "A red dot and the app icon badge (A47)"). Above the
list, `SessionLegend.tsx` draws the legend once — under the
toolbar, `.session-legend`, `role="list"`, the four dots at the rows' size with `legendEntries()`
from `legend.ts`: Working (green), For you (still amber; the pulsing amber is the same colour),
Not running (grey), Error (red) — caption type, secondary ink, no box, no border, and not when the
list is empty. The dot's tooltip (`labels.dotTone`) uses the same words for grey and red and says
"Waiting for you" / "Done" for the two ambers. `tests/SessionsPage.test.tsx` holds the row's word,
the archived prefix, the offline row and the legend; `tests/Sidebar.test.tsx` the sidebar's
sub-line. The third, `.session-cwd`, is the working
directory alone: a lucide `Folder` drawn to the same rule as the device row's laptop (ink, no fill,
stroke 1.5, round caps and joins, 14 px), then the path in mono from `tildePath`. The path truncates
from the head — `direction: rtl` on the span and a `<bdi>` around the text keep the characters in
order while the ellipsis lands at the start — so the folder the path ends in is what survives a
narrow row. Rows are `--row-h-three` tall at every width; the phone-width rules that used to wrap
the status onto its own line are gone with the column they served. `tests/SessionsPage.test.tsx`
holds the row to the three lines, the order on the second and the folder's outline.

The conversation header's line under the title, `device:directory · branch` (`ChatSubLine.tsx`),
cuts its directory from the head the same way, but never past the folder it ends in. The line is a
grid, a column per part, no wider than its text or than the heading. The head before the folder
(`.chat-sub-head`) is the one flexible column, so it is given room last and gives way first, down to
its ellipsis: "…" and the folder are the least the directory gets. The device and the branch are
sized before it and share what is left evenly, a part that needs less than its share keeping its
whole name; only then is either cut, at its tail, never to less than a letter and "…". A browser
never ellipses away a line's first character, so each cut part's line starts with an empty
`::before` of no width: without it Chrome kept the head's last "/" at 320 px and pushed the ellipsis
out of the box ("./gateway"), and a branch cut to one letter lost its ellipsis the same way. The
text keeps every part whole for assistive technology. `tests/ChatHeader.test.tsx` holds the parts.

## Filtering by status

The Sessions toolbar carries a status filter between the search and the agent filter: a `Menu`
(`Popover.tsx`) of **All states**, **Running**, **Waiting** and **Ended** (全部状态, 正在运行, 正在等待,
已结束), always drawn, its button reading the chosen word and named "Filter by status, Waiting" — the
filter, then the word — for a screen reader, and the chosen row marked, All states included. The rule is `matchesStatus` in
`src/components/statusFilter.ts`, and it reads the dot a row shows, `dotTone(state, control, online)`,
rather than the raw state, so what the reader filters on is what they see. The three options that
narrow the list share the five tones between them: every session is in exactly one.

| Option | The dot | Tones | What the session reports |
| --- | --- | --- | --- |
| All states | any | every tone | everything |
| Running | green | `working` | `starting` or `running` |
| Waiting | both ambers | `waiting` and `live` | `needs_approval` or `needs_input`; or `idle` or `readonly` while `control` is not `none` |
| Ended | grey and red | `off` and `failed` | `stopped`; `idle` or `readonly` with `control: none`; `error`; and any state on an offline or unlisted device |

Waiting is the legend's "For you": a question or an approval still to answer and a finished turn
waiting to be read are one colour to the eye, so one option holds both. Ended holds a session on a
device that is offline, or that the gateway no longer lists, because its dot is grey; it also holds
an errored session, because its dot is red and Ended is where the grey and the red go. A session on
a device the gateway never listed counts as offline, as the offline dot on its group already shows.
A state this build has never heard of — a newer device can report one — is grey too, because
`dotTone` returns `off` for it, so it is Ended and the three options leave no gap.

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
- **The empty list says why.** A search is answered first ("Nothing matches that search."); then a
  narrowed status says "Nothing matches that status." and "Choose All states to see every session."
  — unless an agent or a device filter is on too, when the pair is what matched nothing and the
  status cannot be blamed alone: "No session matches these filters." and "Clear a filter to see more
  sessions." (没有符合这些筛选条件的会话。 / 清除一个筛选条件即可查看更多会话。); otherwise it is the
  plain "No sessions yet." The menu is drawn in all of them, so the way back is one choice away.
- `tests/statusFilter.test.ts` holds the rule and the partition, an unknown state included,
  `tests/sessionLayout.test.ts` the selector with a status and the `revealing` flag,
  `tests/SessionsPage.test.tsx` the menu, the narrowing, the reveal, the inert headers, the empty
  wording and the store, `tests/GroupHeader.test.tsx` the locked header and its stylesheet, and
  `tests/Sidebar.test.tsx` the sidebar that does not apply the status and whose own search locks
  its headers.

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
- **Where.** The chat header's title is a button (`.chat-title-btn`, tooltip "Rename") only while it
  is offered, plain text otherwise. A right-click on a Sessions row or a sidebar item, the
  ContextMenu key or Shift+F10 on the focused one, or a sidebar item's More button opens a menu of
  Rename alone
  (`components/ContextMenu.tsx`, `useContextMenu.ts`, `features/sessions/useSessionMenu.tsx`): the
  first item has focus, the arrow keys move, and Escape, Tab, a press outside, a scroll or a resize
  closes it. Close stays the row's own control. The Sessions page and the sidebar own the dialog's
  state, so a row that moves between lists, as one does when its CLI exits, does not take an open
  dialog with it.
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
  the dialog, `tests/session-rename-entries.test.tsx` the three entries and when each is offered,
  `tests/ContextMenu.test.tsx` the menu, `tests/mock-rename.test.ts` the mock device and
  `tests/protocol-fixtures.test.ts` the contract's frames.

## Closing a session a terminal holds (A61)

A row a terminal holds — `control` `terminal` or `shared`, not archived — offers the same Close as
a row the device drives (A39) when its agent lists `close_terminal` on its device and the device is
online (`offersClose` and `canCloseTerminal` in `features/sessions/close.ts`); the capability is
the only question, never a version, and the request is A39's `session.archive {archived: true}`.
The web's Close lives on the Sessions page row alone, as A39's does.

- **It always asks.** `closeQuestion` gives the dialog's paragraphs: "This also quits {agent} in its
  terminal on {device}. Anything typed there and not sent is lost." (随码: "{agent} 在 {device}
  终端里的进程也会退出，终端里尚未发送的内容会丢失。"), with the agent's name as the app draws it and
  the device's as the gateway reports it, and A39's "The agent is still working; what it has not
  finished is lost." after it while the dot is green. The title is "Close this session?" and the
  buttons Close and Cancel. A session the device drives still asks only while it works.
- **A refusal stays in the dialog**, on a line under the question (`ConfirmDialog` takes several
  paragraphs and an `error`): `unsupported` reads "This session can't be closed from here. Close it
  in its terminal.", `conflict` reads the A55 sentence "The session is busy. Try again later."
  (`strings.sessions.busy`, which the rename dialog reads too), and every other code keeps the
  app's words for it (`closeFailure`). The device can take up to about 10 s to answer, and Close
  stays disabled meanwhile. On success the row goes to the Archive by the existing rule.
- `tests/session-close.test.ts` holds the rules, `tests/SessionsPage.test.tsx` the row, the dialog
  in both languages and the refusals, and `tests/mock-close.test.ts` the mock device.

## The device row

`features/devices/DeviceRow.tsx` draws what `docs/DESIGN.md` § "The device row" rules. A lucide
`LaptopMinimal` — a rounded screen over one base line, no fill, round caps and joins, stroke 1.5 —
sits at the leading edge in the ink, the same glyph on every device whatever its platform, because
the app cannot tell a laptop from a desktop and one honest glyph beats a wrong guess; it is what
keeps two devices apart now that no rule is drawn between them, and `--device-glyph` on
`.device-row` is what the lines under the name and the agents on a narrow screen indent past. The
iOS app draws the same path itself, so the two rows carry one mark. The name is the title and nothing repeats it: the hostname and the architecture left
the row for the device's page. The status line carries the online dot, which moved off the name to
sit with the word it belongs to, then "online" or "offline", then the platform as a word from
`platformLabels` in `src/strings.ts` — `macos` → macOS, `linux` → Linux, and a platform that table
does not know printed as the device sent it — and then the session count and the latency or last
seen. There is no client line (A36, `docs/DESIGN.md` § "A device keeps itself current"): the
gateway keeps every device on the wheel it serves, so the row shows no version and no "Update
available", ever; a third line, `.device-client`, appears only while `update_state` is `updating`
("Updating…", the dot pulsing) or `failed` ("Update failed · <reason>"), from `updateNotice` in
`src/stores/devices.ts`. The menu offers Rename and Revoke, and **Retry update** only while the
device is `failed` — disabled with a reason while the device is offline or the gateway serves no
wheel — which confirms with the version it would install and sends `device.update` exactly as A22's
Update did. The device page states no client version or build either: its facts are the hostname,
the platform and the architecture, and it shows the same notice and Retry. `tests/DeviceUpdate.test.tsx`
holds the row and its menu to that, `tests/DevicePage.test.tsx` the page; the mock stages one device
whose automatic update failed so the Retry path is on screen in development.

The agents are their logos alone, evenly spaced and with no name and no version beside them; each
logo is wrapped in a `role="img"` span whose `aria-label` and `title` are the agent's name, so the
row still reads aloud and a hover still names the mark. Versions live on the device page's agent
cards. `tests/DevicesPage.test.tsx` holds the row to all of it — one glyph per row, drawn as an
unfilled `rect` with rounded corners over a horizontal `line` with round caps and joins, the name
once, no hostname and no architecture, the dot inside `.device-status`, and an agent strip whose
text is empty.

## A device's page (A33)

`/devices/:deviceId` is `features/devices/DevicePage.tsx` with its own `device-page.css`. The row
opens it: `DeviceRow` wraps the device's name in a `Link` whose `::after` is stretched over the
whole row, and the row's menu is lifted above that box, so Rename, Update and Revoke keep working
and none of them navigates. The page repeats none of those three actions.

The header is the online dot, the name, `hostname · platform · arch`, and the client version with
the first eight characters of its build. The hostname and the architecture are here alone — the row
dropped both, and this is where someone goes to check them. Then one card per agent with
`available` true, in the device's own order: the agent's logo, its name and version, and under it
one sign-in line per account. A device with no agents says so in one line.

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

**The meters** are drawn for accounts only, because a key has no plan window to measure. A window is
named from `window_minutes` — 300 is *5-hour*, 1440 *24-hour*, 10080 *7-day*, with its scope after
it as *7-day · Fable* — and carries the used share as a fill, the percentage, and *resets 15:40*
today or *resets Tue 22:00* on another day. The fill is the ink colour, the attention colour past
80 % and the danger colour at 100 %; no other colour appears on the page.

**Where the fresh figures live.** `hello` and `agents.updated` carry an account without its windows,
so the devices store never holds one. The page asks `device.agents` when it opens, and
`useDeviceQuota` keeps that reply in the page's own state, under the key of the request that fetched
it — device, reachability, attempt — so a Refresh or another device reads as *Checking…* without the
effect writing that state itself. The stored device is never overwritten, which is what keeps the
list and the new-session drawer from diffing against limits every quarter hour. An offline device is
not asked at all and reads *Offline · quota unavailable* where its meters would be; a
`device_offline` reply says the same; any other refusal, and a per-account `limits_error`, is
repeated in the device's own words with no meter under it.

## Layout and styling

`src/styles/tokens.css` holds every colour, size, radius and shadow, and `src/components/ui.css`
the primitives built on them — `.surface` for a grouped list, `.group-title` for a plain caption
above one, `.group-head` for a caption that doubles as its disclosure control, `.label` for a form
field's label, `.pill`, `.badge`, `.agent-chip`, `.btn` and the status dots. A visual change belongs
in those two files before it belongs in a component. The rules they encode are in `docs/DESIGN.md`:
one canvas, soft surfaces instead of bordered boxes, list rows instead of tables, one hairline
between rows, one filled primary button per surface, tinted rather than outlined chips, and sentence
case everywhere — no `text-transform` in any stylesheet.

**A class name belongs to one feature.** Nothing here is scoped or hashed, so two features that
pick the same name style each other's markup: the accounts screen called its list rows `.user-row`,
which is the chat's own message row, and its hover tint was what appeared under the pointer on a
message bubble. The accounts screen's rows are `.account-row`, `.account-name` and the rest now, and
`tests/css-ownership.test.ts` fails the build when two feature stylesheets take the same root class
again — the first class of a selector, which is what a rule applies to when nothing scopes it. The
message bubble is inert, as `docs/DESIGN.md` rules: neither `.user-row` nor `.user-bubble` has a
hover rule of any kind, because a message is a record and not a control.

At 1024 px and above the chat is two panes with the session sidebar (`features/chat/Sidebar.tsx`,
`sidebar.css`), whose own width is its grid column: `--sidebar-w` open, `--sidebar-rail-w` (52 px)
folded by hand to its rail (`docs/DESIGN.md` § "The chat sidebar"). `useSidebarFold.ts` keeps the
choice in `stores/settings.ts` as `sidebarCollapsed` — per account, and false for a stored state
without it — listens for ⌘. (Apple systems) or Ctrl+. only while the chat page is mounted, ignoring
key repeats, and lets the width slide only after a fold the person asked for. When the fold's commit
has removed what had focus inside the sidebar, it focuses the toggle before the browser paints. The content keeps the width of its state
and `overflow: clip` cuts it while the column slides, so nothing reflows on the way; what a state
does not draw is not rendered at all, and the toggle, New session and the account button stay the
same elements across a fold. The head's and the rail's icon buttons are `components/TooltipButton.tsx`,
whose tooltip (`useTooltip.tsx`) is a portal on the body, hidden from assistive technology. A row
with a menu draws a More button (`SidebarItem.tsx`) that opens the row's context menu through
`useContextMenu`'s `openFrom`. The account button and its menu are `features/account-menu/`
(`AccountButton` at the sidebar's foot, on the rail and in `AppLayout`'s top bar; `AccountMenu`;
`SignOutDialog`, the one Sign out dialog, which the Settings row opens too). Below 1024 px the
sidebar is not drawn, folded or not, the chat runs full width with a back button, and the composer
sticks above the keyboard.

**Narrow windows and large text.** A dialog's footer (`.modal-foot`, `components/overlay.css`)
puts its buttons on more lines when they do not fit, and a label too long for the width wraps
inside its button, which grows to hold it; its least height is the button's usual one, so where
there is room nothing changes. The top bar's tabs give way first: each label (`.tab-label`) is cut
short with an ellipsis, and `.topbar-right` keeps its own width, so the account button is never
covered and the page never scrolls sideways. A page's head (`.page-head`, `layout/layout.css`) gives
its title the room the actions leave, and only when not even the title's longest word fits beside
them do the actions go under it, a button's label wrapping inside it — so at the usual sizes no
page's head moves, and with large text Add device or New session never widens the page. On the
Sessions page every toolbar control may be narrower than its content, so the search field stays
inside the page. A session row's height (`--row-h-three`), like a device row's, is a floor: with
large text its lines wrap onto lines of their own and the row grows to hold them, as does the agent
chip in it. A device's name in its row is drawn in full, never cut short: it wraps at its spaces
and after "-", "_" and "." (`components/BreakableName.tsx` puts a `<wbr>` there, which adds no
text, so the name is read and named as it came), and inside a word only where that word alone is
wider than the line. The conversation header's title takes up to two lines, then ends in an
ellipsis, at every size (`.chat-title-text` inside the Rename button), while its chips and Stop keep
their own width and grow from their 28 px (`tests/large-text.test.tsx`).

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
  320 px, in English or in 中文, or measured in Safari or Firefox. The same holds for the Todos and
  Tasks chips' phone face: the suite checks both faces and reads the rule in `chat.css`, and how
  much of the title shows at 320 px and 390 px has not been measured.
- The permissions of A65 and the notice of A66 are covered by the vitest suites and have not been
  driven in a browser or against a gateway that names a provider: how the dialog lays out at
  390 px and 320 px, in English and in 中文, is untried.
