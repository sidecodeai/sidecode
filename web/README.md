# web — SideCode web app

The browser client for SideCode: devices, sessions, and an instant-messaging style
control surface for Claude Code and Codex sessions running on your machines.
It is a static single-page app; the gateway serves `web/dist` with an SPA fallback.

Everything on the wire follows `protocol/PROTOCOL.md` (protocol version 1). The app never
talks to a device directly — every request and every event goes through the gateway.

## Commands

| Command | What it does |
| --- | --- |
| `npm ci` | Install exactly the pinned dependency tree |
| `npm run dev` | Vite dev server on 5173, proxying `/api` and `/ws` to `http://127.0.0.1:8787` |
| `npm run dev:mock` | The same dev server plus the bundled mock gateway (no gateway or device needed) |
| `npm run mock` | Only the mock gateway, on 8787 |
| `npm run build` | Typecheck, then build to `web/dist` |
| `npm test` | Vitest suite |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run lint` | ESLint (flat config) |

Point the dev server at a different gateway with `RC_GATEWAY=http://host:port npm run dev`.

## Developing against the mock gateway

```
npm run dev:mock      # then open http://localhost:5173 and sign in with: dev
```

`mock/server.ts` implements the app-facing half of the protocol: the HTTP API, `WS /ws/app`
and `WS /ws/stt`. It ships three devices, one of them asleep, and twenty-six sessions
covering the states the UI has to handle. Opening the running session plays a scripted turn:
streamed thinking, streamed Markdown, steps with live output, a failing shell run, two diffs,
an approval, and a question. Answering the
approval and the question drives the turn to completion, in that session or any other remote one
a message was sent to, and Stop takes back the rest of the turn (`mock/turns.ts`).
`POST /api/devices/pairing` starts a pairing that walks `waiting → enrolled → online → agents` over about six seconds, and the STT
socket returns scripted partials and a final transcript. `RC_MOCK_STT=batch` makes it a gateway
whose speech backend transcribes afterwards (`stt.streaming: false`), which sends no partials.
The MCP connector's web half (A71) is mocked too (`mock/connect.ts`): `/connect` asks about the
verified "Example Assistant" or the unverified "Example Helper", Allow returns to
`/api/mock-client/callback`, which shows what the app received, and Settings › Connected apps
lists the admin's two apps and one access token and makes new tokens; `RC_MOCK_MCP=off` answers as
a gateway with the connector off.
`docs/WEB.md` § "The mock gateway" lists the sessions and has the address to open.

The mock and the tests share `mock/fixtures.ts`, so a fixture change shows up in both.

## Layout

```
src/
  protocol/       Wire types (types.ts) and frame/request shapes (frames.ts)
  lib/            api.ts (HTTP), ws.ts (app socket), gateway.ts (socket handle), formatters,
                  refusal.ts (what a form was refused, and at which field)
  stores/         zustand stores: auth, connection, devices, sessions, chat, outbox, settings, board
                  timeline.ts is the pure event -> renderable-items reducer
                  board.ts holds each conversation's task board and its status (A62)
                  suggestions.ts holds the reply suggested in each conversation (A83)
  components/     Glass and corners, buttons, a form's fields, dialogs, menus, tooltips, switches, the agents' marks and their rings
  layout/         Top bar shell, the product mark, and the head of a page that is one card
  features/
    login/        Password sign-in
    devices/      Device list, rename/revoke, Add device modal with live pairing steps
    sessions/     Session list, directory browser and probe
      start/      The new session page: where it runs, the agent and the first message
    chat/         Sidebar, floating header, timeline and its steps, composer, status line
      cards/      What the cards that wait for an answer are made of: a command, an answer's buttons
      board/      The task board (A62): the panel the header's Board opens and every status it draws
    account-menu/ The account button and its menu, at the sidebar's foot and in the top bar
    voice/        Mic capture, 16 kHz PCM16 conversion, live transcription panel
    live/         Voice assistant: the entry, the panel, the call and its saved history
    settings/     Account, web push, voice, about
    connect/      `/connect`, where an app asks to connect to the account through MCP (A71)
    connected-apps/ Settings' Connected apps section and Disconnect (A71)
  push/           Web Push subscription and service worker registration
  styles/         tokens.css (design tokens) and base.css
mock/             Mock gateway, fixtures, scripted turn
tests/            Vitest suites
public/           manifest, service worker, icons, audio worklet
```

Styling is hand-written CSS with tokens from `styles/tokens.css`; there is no CSS framework.
Global tokens and primitives are imported first in `main.tsx` so feature stylesheets override
them rather than the other way round.

Every user-visible string lives in `src/strings.ts`, the English table and the type; the Chinese
table beside it is `src/strings.zh-Hans.ts`.

## Protocol behaviour worth knowing

- **Reconnect** — the app socket backs off exponentially, capped at 5 s, replies to `ping`, and
  treats 60 s without any frame as a half-open connection (mobile NAT never delivers `onclose`).
  After a `1012` close (the gateway restarting) it asks again every second, spread by 15 %, for
  30 s before the usual backoff takes over. Subscriptions are re-issued after every reconnect
  with the latest `since_seq`. A connection away for three seconds in which somebody could be
  looking is said to be lost, and rings and counted times stand still until it is back.
- **Timeline** — a later event with the same `block_id` replaces the earlier one, except
  streaming `delta` events, which append. An event with a `seq` at or below the last applied one
  is dropped unless it carries a block the timeline does not hold or a newer version of one it
  does: that is an event that arrived behind newer ones, and it is merged where it belongs.
  `status`, `meta`, `queue` and `todos` are session state, not timeline rows, so they are folded
  separately from live frames, from a subscribe replay, and from the newest history page
  (amendment A6 also carries a `queue` snapshot on the subscribe reply).
- **Holes and resync** — a live event that skips a `seq` leaves a hole: the timeline keeps the
  last contiguous `seq` beside `lastSeq`, and the chat store asks the device for everything after
  it (`session.history` with `after_seq`, amendment A9) and merges the pages by block id, the
  newer copy of a block winning. A `resync` keeps the transcript the same way: the rows stay
  while the device is asked for what follows the cursor. A jump inside a subscribe reply is not a
  hole, because the gateway may answer from the device's history.
- **Unreadable conversations** — a conversation that could not be read shows why, with a Retry,
  and never "No messages yet", which is only said after a read succeeded and found none. It is
  asked for again by itself when its device comes online and, while it is online, after 2, 4, 8,
  15 and 15 s. What went down with the app's own connection is no such failure: the page goes on
  waiting and opens the conversation again once that is back.
- **Sending** — the composer always sends `mode:"auto"` and lets the device decide: send now
  when idle, steer when the agent advertises `steer`, queue otherwise. The empty field says
  which. "Interrupt and send now" is a separate, explicit action. Two go with `mode:"queue"`
  instead: an entry taken back from the Up next list to be edited, under its `queue_ts` (amendment
  A43), and a slash command sent while a turn runs (A85).
- **Earlier messages** — Up on the first line of the field and Down on the last walk through what
  was sent in the conversation (`src/stores/inputHistory.ts`). The walk is a part of the draft, so
  what was being written waits behind it and is back once a message has left or the conversation
  was, with why it came back if it had. Older pages are read as the walk needs them, ten at the most
  for one press, and what they bring into the field holds Send for a moment. A touch screen has the
  same as a list behind the plus.
- **Slash commands** — a draft that begins with a slash lists the app's own commands first and the
  agent's behind them (`src/features/chat/commands.ts`), as `fixtures/interface/app-commands.json`
  has it. The app's (`appCommands.ts`) open its own controls and send nothing, so they run during a
  turn too, as the agent's do that are `anytime` (A82). Any other of the agent's waits in Up next
  then, or stays in the field where the agent lacks `queue_commands` (A85). A command that only a
  terminal knows stays in the field with a line that says so.
- **Past sessions** — `/resume ` opens the agent's sessions on that computer in the place of the
  command list (`src/features/chat/usePastSessions.ts`). The words behind it are asked for with
  `device.sessions` once the typing has paused for 250 ms, and an answer to other words is dropped. A
  session that is not in the list, or archived there, is brought in with `session.open` first (rule 31).
  `mock/pastSessions.ts` has 34 of Claude Code's on the Mac.
- **Suggested replies** — with `suggestions` on, a conversation that has waited for a message for
  600 ms in a page in front is asked for with `suggestion.get` (`src/features/chat/useSuggestion.ts`),
  once for each `lastSeq` that was answered. The reply stands in the empty field in the
  placeholder's place; only Tab, the right arrow or, on a touch screen, its button writes it
  there, and nothing sends it (rule 29). `mock/suggestions.ts` has one for "Fix flaky auth test"
  once its turn is done.
- **Uncertain delivery** — a `session.send` whose outcome is unknown is never resent
  automatically. The composer shows "Delivery unconfirmed" with a Retry that reuses the same
  request id.
- **Terminal control** — the composer is gated on `control`, never on `state`: a mirrored
  session reports `running` while the terminal drives its turn and `readonly` only when idle
  (amendment A7), so `control: "terminal"` disables the composer, hides Stop and offers
  "Take over" in both cases.
- **Block order** — blocks sort by `first_seq ?? seq` (amendment A8), so a tool call that
  finishes long after it started keeps its place, live and after a reload.
- **Truncated output** — rows fold beyond 20 lines; `output_truncated` adds "Open full output",
  which fetches the untruncated block with `session.block`.
- **Close codes** — 4401 and 4403 end the session and return to login (amendment A4); 1012
  retries every second for 30 s; every other close code reconnects with backoff.
- **Failed actions** — stop, approve, answer, expand, dequeue and setting changes all say why they
  failed in a strip over the composer instead of rejecting silently. The reason stays with the
  conversation the action was for and is shown in no other. It goes when it is dismissed, when
  something else is asked for there, or when it is over: the request was settled, or the connection
  or the computer is back.

## Voice

Tapping the mic opens `WS /ws/stt`, captures the microphone through an AudioWorklet (with a
ScriptProcessor fallback), downsamples to 16 kHz mono PCM16LE with a box filter, and sends ~120 ms
binary frames. While listening, the control row shows a scrolling waveform, the elapsed time and
Done; Done sends `stt.stop` and leaves the transcript in the composer's field to edit and send. A
gateway that streams its words puts partial transcripts in the field as they come; one that
reports `stt.streaming: false` (A57) is asked for none (`partials=0`), and the whole transcript
lands after Done. The mic is hidden when the gateway reports `stt.enabled: false`. `docs/WEB.md`
§ "Voice" has the detail.

## Reading while an agent works

The timeline auto-follows the bottom until the reader scrolls away. From then on it counts new
blocks (not streaming deltas) behind a "Back to latest" button, and only a prepended history
page, with the line that says it is being read, moves the scroll anchor, so content appended below
never drags the viewport down.

## PWA

`public/manifest.webmanifest` and `public/sw.js` are served as-is. The service worker is
registered in production builds only. It is network-first for navigations, cache-first for
hashed assets under `/assets/`, and bypasses `/api`, `/ws`, `/install.sh` and `/dist/`. Only
successful same-origin responses are cached, so a gateway error page never becomes the offline
shell. Push payloads carry only `{rc: {kind, device_id, session_id, device_name}}`; the
notification text is generic and a click focuses or opens
`/sessions/<device_id>/<session_id>` — an already-open tab is routed by the `rc.navigate`
message the app listens for.

A tab opened before a deploy keeps its old entry file, and the first lazy chunk it asks for
afterwards is gone: the gateway answers 404 for a missing `/assets/` file, `vite:preloadError`
and the `ChunkBoundary` around every lazy part keep the page standing, and a floating notice asks
for a reload. Nothing reloads by itself, because drafts live in memory only.

## Responsive

At 1024 px and above the chat is a two-pane layout with the session sidebar, which folds by hand
to a rail of icons and opens again (its toggle, or ⌘. / Ctrl+.). Below that the sidebar is not
drawn (the Sessions page takes its place), the chat runs full width with a back button, and the
composer sticks to the bottom above the keyboard.
