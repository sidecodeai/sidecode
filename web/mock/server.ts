/**
 * Mock gateway for local web development (`npm run dev:mock`).
 *
 * Speaks the app-facing half of PROTOCOL-FROZEN.md: the HTTP API, `WS /ws/app`
 * with scripted devices and sessions, a scripted live turn, pairing progress,
 * history paging, and a fake `WS /ws/stt`.
 */
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { randomUUID } from 'node:crypto';
import { WebSocketServer, type WebSocket } from 'ws';
import type {
  AgentInfo,
  Device,
  Preferences,
  QuestionAnswers,
  Session,
  SessionEvent,
  TodoItem,
  QueuedMessage,
  PastSession,
} from '../src/protocol/types';
import {
  CLIENT_BUILD,
  CLIENT_VERSION,
  GATEWAY_VERSION,
  HOME,
  UNNAMED,
  branchAt,
  commandsFor,
  deviceAgents,
  devices,
  historyFor,
  pastSessionsOn,
  queueFor,
  recentDirs,
  repositoryAt,
  sessions,
  wholeCall,
} from './dataset';
import {
  MEMBER_PASSWORD,
  MEMBER_USERNAME,
  createAccount,
  deleteAccount,
  getAccount,
  isRegistrationOpen,
  listAccounts,
  recordView,
  seedAccounts,
  setRegistrationOpen,
  userView,
  validPassword,
  validUsername,
  type Account,
  type Role,
  type State,
} from './accounts';
import {
  ECHO_DELAY_MS,
  afterDecision,
  codexSharedAfterApproval,
  codexSharedTurn,
  commandScript,
  sharedAfterApproval,
  sharedTurn,
} from './script';
import { turnPlayer, type Said } from './turns';
import { commandLine, commandNow, refusesWords, takenNext, type CommandLine } from './commandLine';
import {
  ANSWER_THE_PROMPT,
  TERMINAL_BUSY,
  TYPING_MS,
  lockedKeys,
  promptOnScreen,
  refusesEscape,
  settingKeys,
  terminalBusy,
  typedSession,
} from './typing';
import { ServedSends, needsResync, replayFor } from './replay';
import { activityFeed } from './activity';
import { endsTheTurn } from './approvalOptions';
import { briefEvent } from './brief';
import { ahead, filesField, heldTs, hold, readQueueTs } from './queue';
import { PIECE_MS, Uploads, type Piece } from './uploads';
import { leftOpen, waitsAtCard } from './leftOpen';
import { dirEntries, makeDir } from './dirs';
import { filePiece } from './files';
import { planRename } from './rename';
import { planTerminalClose } from './closeTerminal';
import { PAST_MS, openedSession, pastHistory, pastPage, pastSessions } from './pastSessions';
import { claimToken, installCommand, pairingCode } from './pairing';
import { emptyPreferences, patchPreferences } from './preferences';
import { FakeShell } from './shell';
import { speech, transcribe } from './speech';
import { clearMark, moveState } from './unseen';
import { CURRENT, OFF, RUN_MS, UPDATING, answerGet, forgetBoard, refusal, run } from './board';
import { suggestionFor } from './suggestions';
import {
  CALLBACK_PATH,
  appsOf,
  callbackPage,
  createToken,
  decide,
  disconnect,
  forgetConnections,
  readRequest,
  seedConnections,
} from './connect';

const PORT = Number(process.env.PORT ?? 8787);
const PASSWORD = process.env.RC_PASSWORD ?? 'dev';
const COOKIE = 'rc_session';
/** Where the gateway says it is, as a real one reads it from `PUBLIC_ORIGIN`. */
const PUBLIC_ORIGIN = 'http://127.0.0.1:5173';

/**
 * A65: who receives what each AI feature sends, as this mock names them. The permissions
 * the app asks for name this provider, so the named words can be seen.
 */
const PROVIDER = 'Example AI';

/**
 * What `/api/config` and `hello` say about speech. A44: the provider detects
 * the language, so there is nothing to list. A57: `RC_MOCK_STT=batch` answers
 * as a gateway whose backend transcribes a recording afterwards; otherwise the
 * words stream, as with the realtime backend.
 */
const STT = {
  enabled: true,
  languages: ['auto'],
  streaming: process.env.RC_MOCK_STT !== 'batch',
  provider_name: PROVIDER,
};

/**
 * A71: the MCP connector's pages (`mock/connect.ts`). `RC_MOCK_MCP=off` answers
 * as a gateway whose operator turned it off: its routes are 404, and Settings
 * has no Connected apps.
 */
const MCP_ENABLED = process.env.RC_MOCK_MCP !== 'off';

/** The connector's API paths, which a gateway with it off answers 404. */
const isConnectorPath = (path: string): boolean =>
  path.startsWith('/api/connect/') || path === '/api/connected-apps' || path.startsWith('/api/connected-apps/');

/** A62: this mock keeps task boards (`mock/board.ts`), for every account. */
const BOARD = { enabled: true, provider_name: PROVIDER };

/** A83: and suggests replies (`mock/suggestions.ts`). */
const SUGGESTIONS = { enabled: true, provider_name: PROVIDER };

/** A29, A65: this mock polishes dictation, naming the same provider. */
const POLISH = { enabled: true, provider_name: PROVIDER };

/* ----------------------------------------------------------------- state */

/** What waits for a terminal to be idle: a message, or a command by its `line` (A85). */
interface Held {
  block_id: string;
  text: string;
  queued_id: string;
  ts: number;
  line: CommandLine | null;
}

const state = {
  devices: structuredClone(devices) as Device[],
  sessions: structuredClone(sessions) as Session[],
  events: new Map<string, SessionEvent[]>(),
  todos: new Map<string, TodoItem[]>(),
  queues: new Map<string, QueuedMessage[]>(),
  pairings: new Map<string, { expires_at: number; timers: NodeJS.Timeout[] }>(),
  /** A23: claim tokens a host asked for; `code` appears once an app claims it. */
  claims: new Map<string, { expires_at: number; code?: string }>(),
  /** A24: the account each login token belongs to. */
  tokens: new Map<string, string>(),
  /** A24: who enrolled each device. The scripted ones are the admin's. */
  deviceOwner: new Map<string, string>(),
  /** A24: who asked for each outstanding pairing code. */
  pairingOwner: new Map<string, string>(),
  /** A35: one row of preferences per account; an absent row is the defaults. */
  preferences: new Map<string, Preferences>(),
  /**
   * A10: messages and commands the device accepted but could not inject yet, per
   * session, in the `ts` order of the queue entries that stand for them (A43).
   */
  held: new Map<string, Held[]>(),
  /** What waits behind a remote turn, in full, by request id: a queue entry only counts the files. */
  waiting: new Map<string, Said & { line: CommandLine | null }>(),
  /** A12: what each `session.send` request id was already answered with. */
  served: new ServedSends(),
  uploads: new Uploads(),
  /** A38: the shells this mock is running, by terminal id. */
  terminals: new Map<string, FakeShell>(),
  /** A38: the ten minutes a detached shell is kept, by terminal id. */
  detached: new Map<string, NodeJS.Timeout>(),
  /** A39: sessions an app closed. Nothing they were still saying gets out. */
  closed: new Set<string>(),
};

seedAccounts(PASSWORD);
for (const device of state.devices) state.deviceOwner.set(device.device_id, 'admin');
seedConnections('admin');

for (const session of state.sessions) {
  const history = historyFor(session.session_id);
  state.events.set(session.session_id, history);
  session.last_seq = history.at(-1)?.seq ?? 0;
}

// A43: what a session holds behind its turn when the mock starts, so Up next,
// its list and an edit can be seen without queueing anything first.
for (const session of state.sessions) {
  const queue = queueFor(session.session_id);
  if (queue.length === 0) continue;
  state.queues.set(session.session_id, queue);
  session.queued = queue.length;
}

/** A73: the line each session shows in a list, and the frame that says it changed. */
const activity = activityFeed((session) =>
  broadcast({
    type: 'session.activity',
    device_id: session.device_id,
    session_id: session.session_id,
    activity: session.activity ?? null,
  }),
);
for (const session of state.sessions) {
  activity.seed(session, state.events.get(session.session_id) ?? []);
}

const findSession = (id: string): Session | undefined =>
  state.sessions.find((s) => s.session_id === id);

/** A turn is under way or stopped to ask, so a message sent now is for it, or waits for its end. */
const inTurn = ({ turn, state }: Session): boolean =>
  turn !== null || state === 'running' || state === 'needs_approval' || state === 'needs_input';

/** Takes sessions away for good, and with them what their apps were still to be told. */
function dropSessions(gone: (session: Session) => boolean): void {
  for (const session of state.sessions.filter(gone)) {
    silence(session);
    activity.forget(session);
  }
  state.sessions = state.sessions.filter((session) => !gone(session));
}

const agentFor = (session: Session): AgentInfo | undefined =>
  state.devices
    .find((d) => d.device_id === session.device_id)
    ?.agents.find((a) => a.agent === session.agent);

/** A81: an agent of a computer, and its sessions there; null for one that cannot look for them. */
function pastOf({ device_id, agent: name }: Record<string, unknown>): {
  agent: AgentInfo | undefined;
  past: PastSession[] | null;
} {
  const agent = state.devices.find((d) => d.device_id === device_id)?.agents.find((a) => a.agent === name);
  if (!agent?.capabilities.includes('past_sessions')) return { agent, past: null };
  const listed = state.sessions.filter((s) => s.device_id === device_id && s.agent === name);
  return { agent, past: pastSessions(listed, pastSessionsOn(String(device_id), agent.agent)) };
}

/** Puts a past session into the list, with what was said in it. */
function bringBack(deviceId: string, agent: AgentInfo, past: PastSession): Session {
  const history = pastHistory(past);
  const session = openedSession(deviceId, past, {
    model: agent.default_model ?? null,
    permission_mode: agent.default_permission_mode ?? null,
    effort: agent.default_effort ?? null,
  });
  session.last_seq = history.length;
  state.sessions.push(session);
  state.events.set(session.session_id, history);
  activity.seed(session, history);
  return session;
}

const blockIdOf = (event: SessionEvent): string | undefined =>
  'block_id' in event && typeof event.block_id === 'string' ? event.block_id : undefined;

/**
 * Amendment A8: every block event carries the seq at which the block first
 * appeared, so an app can order a late-finishing tool call correctly.
 */
function stampFirstSeq(history: readonly SessionEvent[], event: SessionEvent): void {
  const blockId = blockIdOf(event);
  if (!blockId || event.first_seq !== undefined) return;
  const first = history.find((e) => blockIdOf(e) === blockId);
  event.first_seq = first ? (first.first_seq ?? first.seq) : event.seq;
}

function nextSeq(sessionId: string): number {
  const session = findSession(sessionId);
  const seq = (session?.last_seq ?? 0) + 1;
  if (session) session.last_seq = seq;
  return seq;
}

/* ------------------------------------------------------------ connections */

interface AppConn {
  socket: WebSocket;
  /** A24: the account this socket signed in as. */
  username: string;
  subscriptions: Set<string>;
  /** A38: the terminals this connection holds, which it loses when it closes. */
  terminals: Set<string>;
  /** A62: the boards it watches, asked for while subscribed to their sessions. */
  boards: Set<string>;
}

const conns = new Set<AppConn>();

const send = (socket: WebSocket, frame: unknown): void => {
  if (socket.readyState === socket.OPEN) socket.send(JSON.stringify(frame));
};

/**
 * A24: every pushed frame belongs to the account that owns the device it is
 * about, so the owner is read from the frame rather than from every call site.
 */
function ownerOfFrame(frame: unknown): string | undefined {
  const f = frame as {
    type?: string;
    device?: { device_id?: string };
    device_id?: string;
    session?: { device_id?: string };
    code?: string;
  };
  if (f.type === 'pairing.progress') return state.pairingOwner.get(String(f.code));
  const deviceId = f.device?.device_id ?? f.session?.device_id ?? f.device_id;
  return deviceId ? state.deviceOwner.get(deviceId) : undefined;
}

function broadcast(frame: unknown): void {
  const owner = ownerOfFrame(frame);
  for (const conn of conns) {
    if (owner === undefined || conn.username === owner) send(conn.socket, frame);
  }
}

/** A35: a frame that is about the account itself rather than about a device. */
function broadcastTo(username: string, frame: unknown): void {
  for (const conn of conns) {
    if (conn.username === username) send(conn.socket, frame);
  }
}

/** A35: the account's preferences; an account that chose nothing reads off. */
const preferencesOf = (username: string): Preferences =>
  state.preferences.get(username) ?? emptyPreferences();

/**
 * A35 §6.3: a message the person sends into a session with a pending resume
 * cancels it. They got there first, and a second "continue" a minute later
 * would only spend the window again.
 */
function cancelResumeOnSend(sessionId: string): void {
  const session = findSession(sessionId);
  if (!session || session.resume == null) return;
  session.resume = null;
  broadcast({ type: 'session.updated', session });
  emit(sessionId, {
    seq: nextSeq(sessionId),
    ts: Date.now(),
    kind: 'resume',
    status: 'cancelled',
    reason: 'you sent a message',
  });
}

/** The devices and sessions one account may see. */
const devicesOf = (username: string) =>
  state.devices.filter((d) => state.deviceOwner.get(d.device_id) === username);

const sessionsOf = (username: string) =>
  state.sessions.filter((s) => state.deviceOwner.get(s.device_id) === username);

const ownsSession = (username: string, sessionId: string): boolean => {
  const session = findSession(sessionId);
  return session !== undefined && state.deviceOwner.get(session.device_id) === username;
};

function emit(sessionId: string, event: SessionEvent): void {
  // A39: a closed session is over. A scripted step still on its way — the end
  // of the turn the close interrupted — neither reaches an app nor moves the
  // row back out of the Archive.
  if (state.closed.has(sessionId)) return;
  const list = state.events.get(sessionId) ?? [];
  stampFirstSeq(list, event);
  list.push(event);
  state.events.set(sessionId, list);
  const session = findSession(sessionId);
  if (session) {
    // Read first, so that a summary the event changes too already carries the line.
    activity.read(session, event);
    applyToSummary(session, event);
  }
  const deviceId = session?.device_id;
  for (const conn of conns) {
    if (conn.subscriptions.has(sessionId)) {
      // Amendment A5: the gateway knows the device from the socket.
      send(conn.socket, { type: 'session.event', session_id: sessionId, device_id: deviceId, event });
    }
  }
}

/** The events a device publishes the summary for: what an agent says or runs changes none of it. */
const SUMMARY_KINDS: ReadonlySet<SessionEvent['kind']> = new Set([
  'status',
  'meta',
  'todos',
  'turn_started',
  'turn_completed',
  'queue',
]);

function applyToSummary(session: Session, event: SessionEvent): void {
  if (!SUMMARY_KINDS.has(event.kind)) return;
  const sessionId = session.session_id;
  session.updated_at = event.ts;
  if (event.kind === 'status') {
    // A47: a turn that ends, or stops to ask, marks the session; working
    // again clears it. The broadcast below carries the mark either way.
    moveState(session, event.state);
    session.state_detail = event.detail ?? null;
  }
  if (event.kind === 'todos') {
    state.todos.set(sessionId, event.items);
    session.todos = {
      total: event.items.length,
      done: event.items.filter((i) => i.status === 'completed').length,
    };
  }
  if (event.kind === 'turn_started') session.turn = { turn_id: event.turn_id, started_at: event.ts };
  if (event.kind === 'turn_completed') {
    session.turn = null;
    if (event.usage) session.usage = event.usage;
  }
  if (event.kind === 'queue') {
    state.queues.set(sessionId, event.pending);
    session.queued = event.pending.length;
  }
  broadcast({ type: 'session.updated', session });
}

/** Every session's scripted steps, which Stop can take back (`turns.ts`). */
const turns = turnPlayer(
  (sessionId, step) => emit(sessionId, step.event(nextSeq(sessionId), Date.now())),
  (sessionId) => drainQueue(sessionId),
);
const { play, later } = turns;

/**
 * A remote turn, in any session: it stops at its approval and at its question,
 * and only its end takes whatever the queue collected meanwhile.
 */
function playRemote(sessionId: string, said: Said): void {
  const session = findSession(sessionId);
  // Until it has a name, a conversation goes by what was said in it first.
  if (session?.title === '') session.title = titleFrom(said.text);
  turns.startTurn(sessionId, said);
}

const titleFrom = (text: string): string => (text.trim().split('\n', 1)[0] ?? '').slice(0, 60);

/** How long a device takes to give its agent the next message. */
const NEXT_MS = 400;

/**
 * The first in the queue goes next, unless a turn began in the meantime: a
 * message begins one, and a command runs (A85). It keeps its original request id
 * as its `block_id` (A12).
 */
function drainQueue(sessionId: string): void {
  later(sessionId, NEXT_MS, () => {
    const session = findSession(sessionId);
    const [next, ...rest] = state.queues.get(sessionId) ?? [];
    if (!next || !session || inTurn(session)) return;
    emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'queue', pending: rest });
    const { line, ...said } = state.waiting.get(next.id) ?? { text: next.text, blockId: next.id, line: null };
    state.waiting.delete(next.id);
    if (line) runCommand(session, line, next.id);
    else playRemote(sessionId, said);
  });
}

/** A85: the command whose line a `session.send` is, for a device that holds commands; null for a message. */
function lineOf(session: Session, { text, attachments }: Record<string, unknown>): CommandLine | null {
  const holds = agentFor(session)?.capabilities.includes('queue_commands') === true;
  const brings = Array.isArray(attachments) && attachments.length > 0;
  return holds && !brings ? commandLine(String(text ?? ''), commandsFor(session.agent)) : null;
}

/**
 * A27: runs a slash command, whose echo has the id of the request that asked for
 * it, and goes on with the queue behind it. One that needs no turn leaves that to
 * the turn that goes on beside it.
 */
function runCommand(session: Session, { command, argument }: CommandLine, blockId: string): void {
  const sessionId = session.session_id;
  const next = session.control === 'shared' ? flushHeld : drainQueue;
  play(
    sessionId,
    commandScript(session.agent, command.name, argument, blockId),
    command.anytime === true ? undefined : () => next(sessionId),
  );
}

/**
 * A39: `session.archive {archived: true}` closes the session. A real device
 * interrupts the turn, ends what it holds for the agent and only then records
 * the choice, so the mock stops the session's events at once and publishes it
 * archived, unowned and stopped in one go. A working session takes a moment
 * over it, the way ending a process does.
 */
const CLOSE_DELAY_MS = 500;

/** Nothing a session was still going to say is said, not even once it is brought back. */
function silence(session: Session): void {
  state.closed.add(session.session_id);
  turns.cancel(session.session_id);
}

function closeSession(session: Session, done: () => void): void {
  const working = session.state === 'running' || session.state === 'starting';
  // Marked before the wait rather than after it: nothing the agent says while
  // the close is in progress reaches an app or revives the row.
  silence(session);
  const finish = () => {
    session.turn = null;
    session.archived = true;
    session.control = 'none';
    moveState(session, 'stopped');
    // A47: an archived session waits for nobody.
    clearMark(session);
    activity.forget(session);
    session.state_detail = null;
    session.updated_at = Date.now();
    broadcast({ type: 'session.updated', session });
    done();
  };
  if (working) setTimeout(finish, CLOSE_DELAY_MS);
  else finish();
}

/** A15: writing to a closed session brings it back to life. */
function reviveSession(session: Session): void {
  const wasClosed = state.closed.delete(session.session_id);
  if (!wasClosed && !session.archived) return;
  session.archived = false;
  if (session.control === 'none') session.control = 'remote';
  broadcast({ type: 'session.updated', session });
}

/** Ends the running turn as `interrupted`, whatever it had open, and leaves the session idle. */
function interruptTurn(sessionId: string): void {
  const session = findSession(sessionId);
  if (!session?.turn) return;
  for (const event of leftOpen(state.events.get(sessionId) ?? [], Date.now())) {
    emit(sessionId, { ...event, seq: nextSeq(sessionId) });
  }
  emit(sessionId, {
    seq: nextSeq(sessionId),
    ts: Date.now(),
    kind: 'turn_completed',
    turn_id: session.turn.turn_id,
    stop_reason: 'interrupted',
    duration_ms: Date.now() - session.turn.started_at,
  });
  emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'status', state: 'idle' });
}

/* -------------------------------------------------------------- http api */

function json(res: ServerResponse, status: number, body: unknown, headers: Record<string, string> = {}): void {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'Content-Length': Buffer.byteLength(payload),
    ...headers,
  });
  res.end(payload);
}

const unauthorized = (res: ServerResponse): void =>
  json(res, 401, { ok: false, error: { code: 'unauthorized', message: 'sign in first' } });

const failure = (code: string, message: string) => ({ ok: false, error: { code, message } });

/** A29: long enough for the composer to say "Polishing…", short enough to wait. */
const POLISH_DELAY_MS = 600;

/**
 * A29: what a polish model would have done to a dictation, done with two
 * regular expressions — the fillers go, a stammered word is said once, and the
 * sentence starts with a capital and ends with a stop. The real thing reads the
 * conversation too; this one only has to make the flow visible in the app.
 */
function fakePolish(text: string): string {
  const said = text
    .replace(/\b(?:um|uh|erm|you know)\b[,]?\s*/gi, '')
    .replace(/\b(\w+)(\s+\1\b)+/gi, '$1')
    .replace(/\s{2,}/g, ' ')
    .trim();
  if (said.length === 0) return text.trim();
  const sentence = said[0]!.toUpperCase() + said.slice(1);
  return /[.!?]$/.test(sentence) ? sentence : `${sentence}.`;
}

/** A24: the account a request carries, by cookie or by bearer, or nobody. */
function caller(req: IncomingMessage): Account | undefined {
  const cookie = req.headers.cookie ?? '';
  const token =
    /rc_session=([^;]+)/.exec(cookie)?.[1] ??
    req.headers.authorization?.replace(/^Bearer\s+/i, '');
  const username = token ? state.tokens.get(token) : undefined;
  return username ? getAccount(username) : undefined;
}

/** Signs an account in: a token, the cookie header, and the `LoginResponse`. */
function signIn(res: ServerResponse, account: Account): void {
  const token = randomUUID();
  state.tokens.set(token, account.username);
  account.last_login_at = Date.now();
  json(
    res,
    200,
    { ok: true, token, exp: Date.now() + 30 * 86_400_000, user: userView(account) },
    { 'Set-Cookie': `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000` },
  );
}

const deviceCount = (username: string): number => devicesOf(username).length;

async function readBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) chunks.push(chunk as Buffer);
  if (chunks.length === 0) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8')) as Record<string, unknown>;
  } catch {
    return {};
  }
}

type ClaimLookup =
  | { status: 'unknown' | 'expired' }
  | { status: 'live'; request: { expires_at: number; code?: string } };

/** Unknown is a 404 and expired a 410, so the two are never the same answer. */
function lookupClaim(token: string): ClaimLookup {
  const request = state.claims.get(token);
  if (!request) return { status: 'unknown' };
  if (request.expires_at <= Date.now()) {
    state.claims.delete(token);
    return { status: 'expired' };
  }
  return { status: 'live', request };
}

function startPairing(code: string, owner: string): void {
  state.pairingOwner.set(code, owner);
  const timers: NodeJS.Timeout[] = [];
  const emitStep = (delay: number, step: 'waiting' | 'enrolled' | 'online' | 'agents', withDevice = false) =>
    timers.push(
      setTimeout(() => {
        broadcast({
          type: 'pairing.progress',
          code,
          step,
          ...(withDevice ? { device: newDevice(code) } : {}),
        });
      }, delay),
    );
  emitStep(300, 'waiting');
  emitStep(2_600, 'enrolled');
  emitStep(4_200, 'online', true);
  emitStep(6_000, 'agents', true);
  timers.push(
    setTimeout(() => {
      const device = newDevice(code);
      state.deviceOwner.set(device.device_id, owner);
      if (!state.devices.some((d) => d.device_id === device.device_id)) state.devices.push(device);
      broadcast({ type: 'device.updated', device });
    }, 6_100),
  );
  state.pairings.set(code, { expires_at: Date.now() + 10 * 60_000, timers });
}

function newDevice(code: string): Device {
  const template = state.devices[0];
  if (!template) throw new Error('no template device');
  return {
    ...template,
    device_id: `dev-${code.slice(3, 7).toLowerCase()}`,
    name: 'new-laptop',
    hostname: 'new-laptop.local',
    latency_ms: 24,
    created_at: Date.now(),
    last_seen: Date.now(),
  };
}

const server = createServer((req, res) => {
  void handleHttp(req, res).catch(() => {
    json(res, 500, { ok: false, error: { code: 'internal', message: 'mock failure' } });
  });
});

async function handleHttp(req: IncomingMessage, res: ServerResponse): Promise<void> {
  const url = new URL(req.url ?? '/', `http://127.0.0.1:${PORT}`);
  const path = url.pathname;
  const method = req.method ?? 'GET';

  if (path === '/api/health') {
    json(res, 200, {
      ok: true,
      version: GATEWAY_VERSION,
      protocol: 1,
      auth: { mode: 'password', registration_open: isRegistrationOpen() },
    });
    return;
  }

  if (path === '/api/login' && method === 'POST') {
    const body = await readBody(req);
    const username = typeof body.username === 'string' ? body.username.toLowerCase() : '';
    if (username.length === 0) {
      json(res, 400, failure('bad_request', 'username is required'));
      return;
    }
    const account = getAccount(username);
    if (!account || account.password !== body.password) {
      json(res, 401, failure('unauthorized', 'wrong username or password'));
      return;
    }
    if (account.state === 'disabled') {
      json(res, 403, failure('forbidden', 'this account is disabled'));
      return;
    }
    signIn(res, account);
    return;
  }

  // A24: registering makes a member account and signs it in.
  if (path === '/api/register' && method === 'POST') {
    const body = await readBody(req);
    const username = typeof body.username === 'string' ? body.username.toLowerCase() : '';
    const password = typeof body.password === 'string' ? body.password : '';
    if (!isRegistrationOpen()) {
      json(res, 403, failure('forbidden', 'registration is closed'));
      return;
    }
    if (!validUsername(username) || !validPassword(password)) {
      json(res, 400, failure('bad_request', 'username or password outside the rules'));
      return;
    }
    if (getAccount(username)) {
      json(res, 409, failure('conflict', 'that username is taken'));
      return;
    }
    signIn(res, createAccount(username, password, 'member'));
    return;
  }

  if (path === '/install.sh') {
    res.writeHead(200, { 'Content-Type': 'text/x-shellscript' });
    res.end('#!/bin/sh\necho "mock install script"\n');
    return;
  }

  // A23: the host's half of pairing by scanning. The host has no credential
  // yet, so both of these are unauthenticated. The status poll answers at once
  // rather than holding a connection for 25 s the way the gateway does; nothing
  // in the web app polls it, and a developer curling it wants an answer.
  if (path === '/api/pairing/requests' && method === 'POST') {
    const token = claimToken();
    const expires_at = Date.now() + 10 * 60_000;
    state.claims.set(token, { expires_at });
    json(res, 200, { token, expires_at, claim_url: `http://127.0.0.1:5173/pair#${token}` });
    return;
  }

  const claimStatus = /^\/api\/pairing\/requests\/([^/]+)$/.exec(path);
  if (claimStatus && method === 'GET') {
    const token = decodeURIComponent(claimStatus[1] ?? '');
    const lookup = lookupClaim(token);
    if (lookup.status !== 'live') {
      json(res, lookup.status === 'expired' ? 410 : 404, failure('not_found', 'no such request'));
      return;
    }
    if (lookup.request.code === undefined) {
      json(res, 200, { status: 'waiting' });
      return;
    }
    state.claims.delete(token);
    json(res, 200, {
      status: 'claimed',
      code: lookup.request.code,
      expires_at: lookup.request.expires_at,
    });
    return;
  }

  // A71: where the mock apps return to on the browser's own origin.
  if (path === CALLBACK_PATH && method === 'GET') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
    res.end(callbackPage(url.searchParams));
    return;
  }

  if (!MCP_ENABLED && isConnectorPath(path)) {
    json(res, 404, failure('not_found', 'not found'));
    return;
  }

  const account = caller(req);
  if (!account) {
    unauthorized(res);
    return;
  }

  const claim = /^\/api\/pairing\/requests\/([^/]+)\/claim$/.exec(path);
  if (claim && method === 'POST') {
    const token = decodeURIComponent(claim[1] ?? '');
    const lookup = lookupClaim(token);
    if (lookup.status !== 'live') {
      json(res, lookup.status === 'expired' ? 410 : 404, failure('not_found', 'no such request'));
      return;
    }
    if (lookup.request.code !== undefined) {
      json(res, 409, failure('conflict', 'this request was already claimed'));
      return;
    }
    const code = pairingCode();
    lookup.request.code = code;
    startPairing(code, account.username);
    json(res, 200, { code, expires_at: Date.now() + 10 * 60_000 });
    return;
  }

  if (path === '/api/logout' && method === 'POST') {
    for (const [token, username] of state.tokens) {
      if (username === account.username) state.tokens.delete(token);
    }
    json(res, 200, { ok: true }, { 'Set-Cookie': `${COOKIE}=; Path=/; Max-Age=0` });
    return;
  }

  if (path === '/api/session') {
    json(res, 200, { ok: true, user: userView(account), exp: Date.now() + 86_400_000 });
    return;
  }

  // A24: the caller's own password. `admin`'s is RC_PASSWORD, so it is refused.
  if (path === '/api/password' && method === 'POST') {
    const body = await readBody(req);
    if (account.role === 'admin') {
      json(res, 403, failure('forbidden', "the admin's password is RC_PASSWORD"));
      return;
    }
    if (body.current_password !== account.password) {
      json(res, 401, failure('unauthorized', 'wrong current password'));
      return;
    }
    const next = typeof body.new_password === 'string' ? body.new_password : '';
    if (!validPassword(next)) {
      json(res, 400, failure('bad_request', 'password outside the rules'));
      return;
    }
    account.password = next;
    json(res, 200, { ok: true });
    return;
  }

  if (path.startsWith('/api/users') || path === '/api/registration') {
    await handleAccountRoutes(req, res, account, path, method);
    return;
  }

  if (isConnectorPath(path)) {
    await handleConnectorRoutes(req, res, account, url, method);
    return;
  }

  if (path === '/api/config') {
    json(res, 200, {
      public_origin: PUBLIC_ORIGIN,
      stt: STT,
      polish: POLISH,
      board: BOARD,
      suggestions: SUGGESTIONS,
      push: { web_enabled: true, apns_enabled: false },
      version: GATEWAY_VERSION,
      client: { version: CLIENT_VERSION, build: CLIENT_BUILD, url: '/dist/rc_client-latest.whl' },
    });
    return;
  }

  // A35 §3.2: the caller's own account preferences. A change goes out as
  // `preferences.updated` to every app socket of the account; a real gateway
  // also sends the `preferences` frame to its devices, which this mock has none
  // of.
  if (path === '/api/preferences' && method === 'GET') {
    json(res, 200, { preferences: preferencesOf(account.username) });
    return;
  }

  if (path === '/api/preferences' && method === 'PATCH') {
    const body = await readBody(req);
    const outcome = patchPreferences(preferencesOf(account.username), body);
    if ('error' in outcome) {
      json(res, 400, failure('bad_request', `${outcome.error} is not one of the values allowed`));
      return;
    }
    const next = outcome.preferences;
    const boardWasOn = preferencesOf(account.username).task_board === true;
    state.preferences.set(account.username, next);
    broadcastTo(account.username, { type: 'preferences.updated', preferences: next });
    // A62: off deletes every board of the account, and every socket watching one hears so.
    if (boardWasOn && next.task_board !== true) forgetBoardsOf(account.username);
    json(res, 200, { preferences: next });
    return;
  }

  // A29: the two models a configured provider would offer, and a polish that
  // does what the smallest useful model does — drop the fillers and the
  // stammered repeats, and start the sentence with a capital.
  if (path === '/api/polish/models' && method === 'GET') {
    json(res, 200, {
      models: [
        { id: 'gpt-4.1-mini', label: 'gpt-4.1-mini' },
        { id: 'gpt-4.1', label: 'gpt-4.1' },
      ],
    });
    return;
  }

  if (path === '/api/polish' && method === 'POST') {
    const body = await readBody(req);
    const text = typeof body.text === 'string' ? body.text : '';
    if (text.trim().length === 0) {
      json(res, 400, failure('bad_request', 'empty text'));
      return;
    }
    // Long enough to see "Polishing…" in the composer, short enough to wait for.
    setTimeout(() => json(res, 200, { text: fakePolish(text) }), POLISH_DELAY_MS);
    return;
  }

  if (path === '/api/devices' && method === 'GET') {
    json(res, 200, { devices: devicesOf(account.username) });
    return;
  }

  if (path.startsWith('/api/devices/pairing')) {
    if (method === 'POST') {
      const code = pairingCode();
      startPairing(code, account.username);
      const command = installCommand(PUBLIC_ORIGIN, code);
      json(res, 200, {
        code,
        expires_at: Date.now() + 10 * 60_000,
        install: { macos: command, linux: command },
      });
      return;
    }
    if (method === 'DELETE') {
      const code = decodeURIComponent(path.split('/').pop() ?? '');
      state.pairings.get(code)?.timers.forEach(clearTimeout);
      state.pairings.delete(code);
      json(res, 200, { ok: true });
      return;
    }
  }

  const deviceMatch = /^\/api\/devices\/([^/]+)$/.exec(path);
  if (deviceMatch) {
    const deviceId = decodeURIComponent(deviceMatch[1] ?? '');
    const device = devicesOf(account.username).find((d) => d.device_id === deviceId);
    if (!device) {
      json(res, 404, { ok: false, error: { code: 'not_found', message: 'no such device' } });
      return;
    }
    if (method === 'PATCH') {
      const body = await readBody(req);
      device.name = String(body.name ?? device.name);
      broadcast({ type: 'device.updated', device });
      json(res, 200, { device });
      return;
    }
    if (method === 'DELETE') {
      state.devices = state.devices.filter((d) => d.device_id !== deviceId);
      dropSessions((s) => s.device_id === deviceId);
      broadcast({ type: 'device.removed', device_id: deviceId });
      state.deviceOwner.delete(deviceId);
      json(res, 200, { ok: true });
      return;
    }
  }

  if (path === '/api/sessions') {
    const deviceId = url.searchParams.get('device_id');
    const archived = url.searchParams.get('archived');
    json(res, 200, {
      sessions: sessionsOf(account.username)
        .filter((s) => (deviceId ? s.device_id === deviceId : true))
        .filter((s) => (archived === null ? true : String(s.archived) === archived)),
    });
    return;
  }

  if (path === '/api/push/web/vapid') {
    json(res, 200, { public_key: 'BJ' + 'x'.repeat(85) });
    return;
  }

  if (path === '/api/push/web/subscribe') {
    json(res, 200, { ok: true });
    return;
  }

  json(res, 404, { ok: false, error: { code: 'not_found', message: `no route for ${path}` } });
}

/* --------------------------------------------------------------- accounts */

/** A24 §3.9: the admin's account routes. Everyone else gets `403`. */
async function handleAccountRoutes(
  req: IncomingMessage,
  res: ServerResponse,
  account: Account,
  path: string,
  method: string,
): Promise<void> {
  if (account.role !== 'admin') {
    json(res, 403, failure('forbidden', 'admin only'));
    return;
  }

  if (path === '/api/registration' && method === 'PATCH') {
    const body = await readBody(req);
    setRegistrationOpen(body.open === true);
    json(res, 200, { open: isRegistrationOpen() });
    return;
  }

  if (path === '/api/users' && method === 'GET') {
    json(res, 200, {
      users: listAccounts().map((a) => recordView(a, deviceCount(a.username))),
      registration_open: isRegistrationOpen(),
    });
    return;
  }

  if (path === '/api/users' && method === 'POST') {
    const body = await readBody(req);
    const username = typeof body.username === 'string' ? body.username.toLowerCase() : '';
    const password = typeof body.password === 'string' ? body.password : '';
    const role: Role = body.role === 'admin' ? 'admin' : 'member';
    if (!validUsername(username) || !validPassword(password)) {
      json(res, 400, failure('bad_request', 'username or password outside the rules'));
      return;
    }
    if (getAccount(username)) {
      json(res, 409, failure('conflict', 'that username is taken'));
      return;
    }
    const created = createAccount(username, password, role);
    json(res, 200, { user: recordView(created, 0) });
    return;
  }

  const target = /^\/api\/users\/([^/]+)$/.exec(path);
  const subject = target ? getAccount(decodeURIComponent(target[1] ?? '')) : undefined;
  if (!target) {
    json(res, 404, failure('not_found', `no route for ${path}`));
    return;
  }
  if (!subject) {
    json(res, 404, failure('not_found', 'no such account'));
    return;
  }

  if (method === 'PATCH') {
    const body = await readBody(req);
    const demoting = body.role !== undefined && body.role !== 'admin';
    const disabling = body.state !== undefined && body.state !== 'active';
    if (subject.username === 'admin' && (demoting || disabling || body.password !== undefined)) {
      json(res, 409, failure('conflict', 'the admin account cannot be changed'));
      return;
    }
    if (body.password !== undefined) {
      if (typeof body.password !== 'string' || !validPassword(body.password)) {
        json(res, 400, failure('bad_request', 'password outside the rules'));
        return;
      }
      subject.password = body.password;
    }
    if (body.role === 'admin' || body.role === 'member') subject.role = body.role as Role;
    if (body.state === 'active' || body.state === 'disabled') {
      subject.state = body.state as State;
      // A24: disabling signs the account out everywhere.
      if (subject.state === 'disabled') signOutEverywhere(subject.username);
    }
    json(res, 200, { user: recordView(subject, deviceCount(subject.username)) });
    return;
  }

  if (method === 'DELETE') {
    if (subject.username === 'admin') {
      json(res, 409, failure('conflict', 'the admin account cannot be deleted'));
      return;
    }
    removeAccount(subject.username);
    json(res, 200, { ok: true });
    return;
  }

  json(res, 404, failure('not_found', `no route for ${path}`));
}

/** Closes every app socket of an account and drops its login tokens. */
function signOutEverywhere(username: string): void {
  for (const [token, owner] of state.tokens) {
    if (owner === username) state.tokens.delete(token);
  }
  for (const conn of conns) {
    if (conn.username === username) conn.socket.close(4401, 'account disabled');
  }
}

/**
 * A71: the request `/connect` reads, Allow and Cancel, the account's
 * connected apps and its access tokens (`mock/connect.ts`). The page names the
 * account by its username; the Settings routes refuse in the gateway's usual
 * envelope, the connection page's in OAuth's.
 */
async function handleConnectorRoutes(
  req: IncomingMessage,
  res: ServerResponse,
  account: Account,
  url: URL,
  method: string,
): Promise<void> {
  const path = url.pathname;
  const origin = appOrigin(req);
  if (path === '/api/connect/request' && method === 'GET') {
    const { status, body } = readRequest(url.searchParams, account.username, account.username, origin);
    json(res, status, body);
    return;
  }
  if (path === '/api/connect/decision' && method === 'POST') {
    const { status, body } = decide(await readBody(req), account.username, origin);
    json(res, status, body);
    return;
  }
  if (path === '/api/connected-apps' && method === 'GET') {
    json(res, 200, { apps: appsOf(account.username) });
    return;
  }
  if (path === '/api/connected-apps/tokens' && method === 'POST') {
    const { status, body } = createToken(account.username, await readBody(req));
    json(res, status, body);
    return;
  }
  const one = /^\/api\/connected-apps\/([^/]+)$/.exec(path);
  if (one && method === 'DELETE') {
    if (disconnect(account.username, decodeURIComponent(one[1] ?? ''))) {
      res.writeHead(204);
      res.end();
    } else {
      json(res, 404, failure('not_found', 'no such connected app'));
    }
    return;
  }
  json(res, 404, failure('not_found', 'not found'));
}

/**
 * The page the browser came from — Vite's dev server, which proxies `/api`
 * here with the original Host — so an app's return address is checked against
 * the origin the page was opened on.
 */
function appOrigin(req: IncomingMessage): string {
  const origin = req.headers.origin;
  if (typeof origin === 'string' && origin.length > 0) return origin;
  return `http://${req.headers.host ?? '127.0.0.1:5173'}`;
}

/** A24: deleting takes the devices, their sessions and the pairing codes too. */
function removeAccount(username: string): void {
  signOutEverywhere(username);
  forgetConnections(username);
  for (const device of devicesOf(username)) {
    state.deviceOwner.delete(device.device_id);
    dropSessions((s) => s.device_id === device.device_id);
  }
  state.devices = state.devices.filter((d) => state.deviceOwner.has(d.device_id));
  for (const [code, owner] of state.pairingOwner) {
    if (owner !== username) continue;
    state.pairings.get(code)?.timers.forEach(clearTimeout);
    state.pairings.delete(code);
    state.pairingOwner.delete(code);
  }
  deleteAccount(username);
}

/* ---------------------------------------------------------------- ws/app */

const appWss = new WebSocketServer({ noServer: true });
const sttWss = new WebSocketServer({ noServer: true });

server.on('upgrade', (req, socket, head) => {
  const url = new URL(req.url ?? '/', `http://127.0.0.1:${PORT}`);
  if (url.pathname === '/ws/app') {
    const account = caller(req);
    if (!account) {
      socket.destroy();
      return;
    }
    appWss.handleUpgrade(req, socket, head, (ws) => onAppSocket(ws, account));
    return;
  }
  if (url.pathname === '/ws/stt') {
    const account = caller(req);
    const partials = url.searchParams.get('partials') !== '0';
    sttWss.handleUpgrade(req, socket, head, (ws) => onSttSocket(ws, account, partials));
    return;
  }
  socket.destroy();
});

/** An app has connected. The tests do so without a port. */
export function onAppSocket(socket: WebSocket, account: Account): void {
  const conn: AppConn = {
    socket,
    username: account.username,
    subscriptions: new Set(),
    terminals: new Set(),
    boards: new Set(),
  };
  conns.add(conn);

  send(socket, {
    type: 'hello',
    protocol: 1,
    gateway_version: GATEWAY_VERSION,
    user: userView(account),
    devices: devicesOf(account.username),
    sessions: sessionsOf(account.username),
    stt: STT,
    polish: POLISH,
    board: BOARD,
    suggestions: SUGGESTIONS,
    // A35: absent here would be a gateway too old for the switch, which is what
    // the app draws disabled; this one holds them.
    preferences: preferencesOf(account.username),
    server_time: Date.now(),
  });

  const ping = setInterval(() => send(socket, { type: 'ping' }), 25_000);

  socket.on('message', (raw) => {
    let frame: Record<string, unknown>;
    try {
      frame = JSON.parse(String(raw)) as Record<string, unknown>;
    } catch {
      return;
    }
    handleAppFrame(conn, frame);
  });

  socket.on('close', () => {
    clearInterval(ping);
    conns.delete(conn);
    // A38: the gateway's `terminal.detach` — the shell keeps running, with its
    // scrollback, for ten minutes, and any socket of the account may attach.
    for (const terminalId of conn.terminals) detachTerminal(terminalId);
    conn.terminals.clear();
  });
}

const reply = (conn: AppConn, id: unknown, result: unknown): void =>
  send(conn.socket, { type: 'reply', id, ok: true, result });

const replyError = (conn: AppConn, id: unknown, code: string, message: string): void =>
  send(conn.socket, { type: 'reply', id, ok: false, error: { code, message } });

/** Answer a `session.send` and remember the answer, so a Retry repeats it. */
const replySend = (conn: AppConn, id: unknown, sessionId: string, result: unknown): void => {
  state.served.record(sessionId, id, result);
  reply(conn, id, result);
};

/* ------------------------------------------------------------- A38 terminals */

/** §7.3: four shells per device, and ten minutes for a detached one. */
const MAX_TERMINALS = 4;
const DETACH_MS = 10 * 60_000;

const promptFor = ({ platform, name }: Device, user = platform === 'macos' ? 'me' : 'ci'): string =>
  platform === 'macos' ? `${user}@${name} ~ % ` : `${user}@${name}:~$ `;

/** A column or row count the schema would accept, or null. */
function extent(value: unknown, max: number): number | null {
  if (typeof value !== 'number' || !Number.isInteger(value)) return null;
  return value >= 1 && value <= max ? value : null;
}

const sinkFor = (conn: AppConn, deviceId: string, terminalId: string) => ({
  output: (data: string, seq: number) =>
    send(conn.socket, {
      type: 'terminal.output',
      terminal_id: terminalId,
      device_id: deviceId,
      seq,
      data,
    }),
  exited: (code: number) => {
    send(conn.socket, {
      type: 'terminal.exited',
      terminal_id: terminalId,
      device_id: deviceId,
      code,
    });
    forgetTerminal(terminalId);
  },
});

function forgetTerminal(terminalId: string): void {
  const timer = state.detached.get(terminalId);
  if (timer) clearTimeout(timer);
  state.detached.delete(terminalId);
  state.terminals.delete(terminalId);
  for (const conn of conns) conn.terminals.delete(terminalId);
}

/** The gateway's `terminal.detach`: the shell lives on, with nobody watching. */
function detachTerminal(terminalId: string): void {
  const shell = state.terminals.get(terminalId);
  if (!shell) return;
  shell.detach();
  const timer = setTimeout(() => {
    shell.close(0);
    forgetTerminal(terminalId);
  }, DETACH_MS);
  timer.unref();
  state.detached.set(terminalId, timer);
}

/** The shell this request names, when the caller may have it. */
function terminalOf(conn: AppConn, frame: Record<string, unknown>): FakeShell | null {
  const shell = state.terminals.get(String(frame.terminal_id ?? ''));
  if (!shell || shell.deviceId !== String(frame.device_id ?? '')) return null;
  return conn.terminals.has(String(frame.terminal_id ?? '')) ? shell : null;
}

/* ------------------------------------------------------------ A62 task boards */

/** Why the account's boards are not kept, or null: on. */
const boardRefusal = (username: string) => refusal(preferencesOf(username).task_board === true);

/** `board.updated` to every socket watching the session's board. */
function sendBoardUpdate(sessionId: string, deviceId: string, board: unknown, status: unknown): void {
  for (const conn of conns) {
    if (conn.boards.has(sessionId)) {
      send(conn.socket, { type: 'board.updated', session_id: sessionId, device_id: deviceId, board, status });
    }
  }
}

/** A run a moment later, unless the session went or the board was turned off meanwhile. */
function runBoardSoon(session: Session, rebuild: boolean): void {
  const timer = setTimeout(() => {
    if (findSession(session.session_id) === undefined) return;
    if (boardRefusal(state.deviceOwner.get(session.device_id) ?? '') !== null) return;
    const board = run(session.session_id, session.device_id, rebuild);
    sendBoardUpdate(session.session_id, session.device_id, board, CURRENT);
  }, RUN_MS);
  timer.unref();
}

/** The account turned the board off: every board of it goes, and every socket watching one hears so. */
function forgetBoardsOf(username: string): void {
  for (const session of sessionsOf(username)) {
    forgetBoard(session.session_id);
    sendBoardUpdate(session.session_id, session.device_id, null, OFF);
  }
}

/**
 * `board.get` and `board.refresh`, answered from what is kept and the account's
 * verdict; a socket subscribed to the session watches the board from then on.
 */
function handleBoardFrame(conn: AppConn, type: string, frame: Record<string, unknown>): void {
  const id = frame.id;
  if (typeof frame.session_id !== 'string' || frame.session_id === '') {
    return replyError(conn, id, 'bad_request', 'session_id is required');
  }
  if (frame.rebuild !== undefined && typeof frame.rebuild !== 'boolean') {
    return replyError(conn, id, 'bad_request', 'rebuild must be a boolean');
  }
  const session = findSession(frame.session_id);
  if (!session) return replyError(conn, id, 'not_found', 'no such session');
  if (conn.subscriptions.has(session.session_id)) conn.boards.add(session.session_id);
  const refused = boardRefusal(conn.username);
  if (type === 'board.get') {
    const { board, status, build } = answerGet(session.session_id, session.device_id, refused);
    reply(conn, id, { board, status });
    if (build) runBoardSoon(session, false);
    return;
  }
  if (refused) return reply(conn, id, { status: refused });
  reply(conn, id, { status: UPDATING });
  runBoardSoon(session, frame.rebuild === true);
}

/* ------------------------------------------------------- A83 suggested replies */

/** `suggestion.get`, answered from the conversation as it stands. */
function handleSuggestion(conn: AppConn, frame: Record<string, unknown>): void {
  const id = frame.id;
  if (typeof frame.session_id !== 'string' || frame.session_id === '') {
    return replyError(conn, id, 'bad_request', 'session_id is required');
  }
  const session = findSession(frame.session_id);
  if (!session) return replyError(conn, id, 'not_found', 'no such session');
  const preferences = preferencesOf(conn.username);
  reply(conn, id, suggestionFor({
    on: preferences.suggestions === true,
    session,
    events: state.events.get(session.session_id) ?? [],
    language: preferences.language ?? 'en',
  }));
}

/** What the gateway answers itself. Every other request is the device's, which has to be there. */
const ANSWERED_HERE: ReadonlySet<string> = new Set([
  'pong',
  'session.subscribe',
  'session.unsubscribe',
  'session.seen',
  'board.get',
  'board.refresh',
  'suggestion.get',
]);

/** Whether a request is for a device that is offline: the one it names, or its session's. */
function asksOffline(type: string, sessionId: string, deviceId: string): boolean {
  if (ANSWERED_HERE.has(type)) return false;
  const asked = findSession(sessionId)?.device_id ?? deviceId;
  return state.devices.some((device) => device.device_id === asked && !device.online);
}

function handleAppFrame(conn: AppConn, frame: Record<string, unknown>): void {
  const id = frame.id;
  const type = String(frame.type ?? '');
  const sessionId = String(frame.session_id ?? '');
  const deviceId = String(frame.device_id ?? '');

  // A24: another account's session or device is answered exactly like one that
  // does not exist. A session or device this gateway has never heard of falls
  // through to the handler, which words its own `not_found`.
  const foreignSession = findSession(sessionId) !== undefined && !ownsSession(conn.username, sessionId);
  const foreignDevice =
    state.deviceOwner.has(deviceId) && state.deviceOwner.get(deviceId) !== conn.username;
  if (type !== 'pong' && (foreignSession || foreignDevice)) {
    return replyError(conn, id, 'not_found', 'no such session');
  }
  if (asksOffline(type, sessionId, deviceId)) {
    return replyError(conn, id, 'device_offline', 'the device is offline');
  }

  switch (type) {
    case 'pong':
      return;

    case 'session.subscribe': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      conn.subscriptions.add(sessionId);
      const sinceSeq = typeof frame.since_seq === 'number' ? frame.since_seq : undefined;
      const all = state.events.get(sessionId) ?? [];
      // §6.2: the buffer is bounded, and a cursor it no longer covers is told
      // to reload from history instead of being answered with a gap.
      const resync = needsResync(all, sinceSeq);
      const events = replayFor(all, sinceSeq);
      const pending = state.queues.get(sessionId);
      reply(conn, id, {
        session,
        events,
        resync,
        // Amendment A6: the latest queue snapshot, omitted when none was seen.
        ...(pending ? { queue: { pending } } : {}),
      });
      if (sessionId === 'ses-flaky' && (session.state === 'running' || session.state === 'starting')) {
        maybeStartDemoTurn();
      }
      return;
    }

    case 'session.unsubscribe':
      conn.subscriptions.delete(sessionId);
      conn.boards.delete(sessionId);
      return;

    // A62: the gateway's own, never a device's. Off is a status rather than an
    // error.
    case 'board.get':
    case 'board.refresh':
      return handleBoardFrame(conn, type, frame);

    // A83: the gateway's own as well, and every way of having nothing is a reply.
    case 'suggestion.get':
      return handleSuggestion(conn, frame);

    // A47 §6.2: the person has the conversation in front of them. Handled
    // here, never by a device; idempotent, and every socket of the account
    // hears of it only when there was a mark to clear.
    case 'session.seen': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      const cleared = clearMark(session);
      reply(conn, id, {});
      if (cleared) broadcast({ type: 'session.updated', session });
      return;
    }

    case 'session.history': {
      const all = state.events.get(sessionId) ?? [];
      const beforeSeq = typeof frame.before_seq === 'number' ? frame.before_seq : Infinity;
      const limit = typeof frame.limit === 'number' ? Math.min(frame.limit, 1000) : 200;
      // A60: a brief page cuts every tool call; `session.block` has the rest.
      const shape = (events: SessionEvent[]): SessionEvent[] =>
        frame.brief === true ? events.map(briefEvent) : events;
      if (typeof frame.after_seq === 'number') {
        // A9: forward from a cursor, oldest first, which is how a gap is filled.
        const after = frame.after_seq;
        const newer = historyEvents(all, Infinity).filter((e) => e.seq > after);
        const next = newer.slice(0, limit);
        reply(conn, id, { events: shape(next), has_more: next.length < newer.length });
        return;
      }
      const final = historyEvents(all, beforeSeq);
      const page = final.slice(Math.max(0, final.length - limit));
      reply(conn, id, { events: shape(page), has_more: page.length < final.length });
      return;
    }

    case 'session.block': {
      const blockId = String(frame.block_id ?? '');
      const all = state.events.get(sessionId) ?? [];
      const latest = [...all].reverse().find((e) => 'block_id' in e && e.block_id === blockId);
      if (!latest) return replyError(conn, id, 'not_found', 'no such block');
      reply(conn, id, { event: latest.kind === 'tool_call' ? wholeCall(latest) : latest });
      return;
    }

    // A77: a file an agent named, a moment later, as one that is read on another computer comes.
    case 'session.file': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'unknown session');
      const piece = filePiece(String(frame.path ?? ''), session.cwd, Number(frame.offset ?? 0));
      setTimeout(() => {
        if ('error' in piece) replyError(conn, id, piece.error.code, piece.error.message);
        else reply(conn, id, piece);
      }, 250);
      return;
    }

    case 'session.create': {
      const deviceId = String(frame.device_id ?? '');
      const cwd = String(frame.cwd ?? HOME[deviceId] ?? '/');
      const branch = branchAt(deviceId, cwd);
      const session: Session = {
        session_id: `ses-${randomUUID().slice(0, 8)}`,
        device_id: deviceId,
        agent: String(frame.agent ?? 'claude'),
        title: titleFrom(String(frame.title ?? frame.first_message ?? UNNAMED)),
        cwd,
        git: branch && { ...branch, ahead: 0, behind: 0, worktree: Boolean(frame.worktree) },
        state: 'idle',
        state_detail: null,
        origin: 'remote',
        control: 'remote',
        model: (frame.model as string) ?? null,
        permission_mode: (frame.permission_mode as string) ?? null,
        effort: (frame.effort as string) ?? null,
        created_at: Date.now(),
        updated_at: Date.now(),
        last_seq: 0,
        archived: false,
        turn: null,
        todos: null,
        usage: null,
        queued: 0,
      };
      state.sessions.push(session);
      state.events.set(session.session_id, []);
      broadcast({ type: 'session.updated', session });
      reply(conn, id, { session });
      if (typeof frame.first_message === 'string' && frame.first_message.length > 0) {
        // No `session.send` behind it, so the device mints the block id here.
        const firstMessage = frame.first_message;
        later(session.session_id, NEXT_MS, () => playRemote(session.session_id, { text: firstMessage }));
      }
      return;
    }

    case 'session.send': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      // §8 rule 7 and A12: a Retry reuses the request id, and a device that
      // already took that message answers it again without delivering it
      // twice. This is the whole reason a Retry is safe.
      const already = state.served.answerFor(sessionId, id);
      if (already !== undefined) return reply(conn, id, already);
      // A43: `queue_ts` puts an edited message back in the place it left, and
      // anything but a non-negative integer is refused before anything happens.
      const queueTs = readQueueTs(frame.queue_ts);
      if (queueTs === null) {
        return replyError(conn, id, 'bad_request', 'queue_ts must be a non-negative integer');
      }
      const line = lineOf(session, frame);
      const refused = line && refusesWords(session.agent, line);
      if (refused) return replyError(conn, id, 'bad_request', refused);
      // A82: it is answered beside whatever goes on, and changes nothing about that.
      if (line?.command.anytime === true) {
        replySend(conn, id, sessionId, { accepted: 'sent' });
        return runCommand(session, line, String(id));
      }
      cancelResumeOnSend(sessionId);
      reviveSession(session);
      // A10 §6.3: a shared session accepts every send; the device decides
      // between injecting now and holding until the terminal turn ends.
      if (session.control === 'shared') return sharedSend(conn, id, session, frame, queueTs, line);
      if (session.control === 'terminal') {
        return replyError(conn, id, 'conflict', 'controlled by terminal; take over first');
      }
      const text = String(frame.text ?? '');
      const mode = String(frame.mode ?? 'auto');
      const attachments = state.uploads.claim(session.device_id, frame.attachments);
      if (attachments === null) return replyError(conn, id, 'not_found', 'a file is not on this computer');
      const said: Said = { text, blockId: String(id), attachments };
      // `interrupt` on a running turn ends it as Stop does, so nothing of it
      // arrives once the next thing has started.
      const stopped = mode === 'interrupt' && inTurn(session);
      if (stopped) {
        turns.cancel(sessionId);
        interruptTurn(sessionId);
      }
      const queue = state.queues.get(sessionId) ?? [];
      // What waits already goes first, also in the moment before it is taken.
      const waits = inTurn(session) || queue.length > 0;
      // A85: a command that stopped the turn is the next to run.
      const isNext = stopped && line !== null;
      // Both that one and what is for the queue go by it whether anything waits or not, and are
      // answered before their turn comes: a command can take minutes.
      if (mode === 'queue' || isNext || (waits && mode !== 'interrupt')) {
        // A12: the queue entry keeps the request id all the way to its
        // `user_message`, so the app can correlate the row it already shows.
        // A43: it is held in `ts` order, with the number of its files.
        const queuedId = String(id);
        const entry = {
          id: queuedId,
          text,
          ts: heldTs(queue, isNext ? ahead(queue) : queueTs, Date.now()),
          ...filesField(frame.attachments),
        };
        state.waiting.set(queuedId, { ...said, line });
        const pending = hold(queue, entry);
        emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'queue', pending });
        replySend(conn, id, sessionId, { accepted: 'queued', queued_id: queuedId });
        if (isNext || !waits) drainQueue(sessionId);
        return;
      }
      replySend(conn, id, sessionId, { accepted: 'sent' });
      if (line) runCommand(session, line, String(id));
      else playRemote(sessionId, said);
      return;
    }

    // A27: what the session's agent offers now. An agent without the
    // capability answers `unsupported`, and the apps draw none of its own.
    case 'session.commands': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      if (!agentFor(session)?.capabilities.includes('commands')) {
        return replyError(conn, id, 'unsupported', 'this agent has no slash commands');
      }
      reply(conn, id, { commands: commandsFor(session.agent) });
      return;
    }

    // A27: run one. The result is `{}`; the echo and the outcome are events,
    // the echo under this request's own id.
    case 'session.command': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      if (!agentFor(session)?.capabilities.includes('commands')) {
        return replyError(conn, id, 'unsupported', 'this agent has no slash commands');
      }
      const name = String(frame.name ?? '');
      const command = commandsFor(session.agent).find((one) => one.name === name);
      // A82: what the device answers itself waits for nobody, a terminal in control included.
      if (session.control === 'terminal' && command?.anytime !== true) {
        return replyError(conn, id, 'conflict', 'controlled by terminal; take over first');
      }
      if (!command) return replyError(conn, id, 'not_found', `no command named /${name}`);
      const line = commandNow(session.agent, command, String(frame.argument ?? '').trim());
      const refused = refusesWords(session.agent, line);
      if (refused) return replyError(conn, id, 'bad_request', refused);
      if (command.anytime !== true) {
        // A40: on a session the device types into, a running turn is a busy
        // terminal rather than a busy agent, and the words say so.
        if (typedSession(session, agentFor(session))) {
          if (terminalBusy(session)) return replyError(conn, id, 'conflict', TERMINAL_BUSY);
        } else if (inTurn(session)) {
          return replyError(conn, id, 'conflict', 'wait for the turn to finish');
        }
        cancelResumeOnSend(sessionId);
      }
      reply(conn, id, {});
      runCommand(session, line, String(id));
      return;
    }

    case 'session.stop': {
      const session = findSession(sessionId);
      // A10 §6.3: an attachment that carries no interrupt leaves Stop to the
      // terminal, whatever the agent's `interrupt` capability says.
      if (session?.control === 'shared' && agentFor(session)?.shared_interrupt !== true) {
        return replyError(conn, id, 'unsupported', 'stop it in the terminal');
      }
      // A42: on a terminal the device types into, Stop is a single Escape, and
      // the CLI would spend it on the prompt it has up rather than on the turn.
      // Idle, the Escape is not worth typing: the reply is `{}` and nothing
      // else happens, because `interruptTurn` has no turn to end.
      const refused = session && refusesEscape(session, agentFor(session));
      if (refused) return replyError(conn, id, 'conflict', refused);
      // A remote turn ends here: the rest of its script never arrives, and, as
      // a device does after an interrupt, the queue goes on.
      const remote = session !== undefined && session.control !== 'shared';
      if (remote) turns.cancel(sessionId);
      interruptTurn(sessionId);
      reply(conn, id, {});
      if (remote) drainQueue(sessionId);
      return;
    }

    case 'session.approve': {
      const requestId = String(frame.request_id ?? '');
      const optionId = String(frame.option_id ?? '');
      const session = findSession(sessionId);
      const shared = session?.control === 'shared';
      const all = state.events.get(sessionId) ?? [];
      const approval = [...all]
        .reverse()
        .find((e) => e.kind === 'approval' && e.request_id === requestId);
      // A11 clarification 2: the app may only send back an option the block
      // offered. A Claude relay offers Allow and Deny; the Codex daemon offers
      // whatever `availableDecisions` held.
      const chosen =
        approval?.kind === 'approval'
          ? approval.options.find((option) => option.id === optionId)
          : undefined;
      if (approval && !chosen) {
        return replyError(conn, id, 'bad_request', 'that option was not offered');
      }
      if (approval && approval.kind === 'approval') {
        emit(sessionId, {
          ...approval,
          seq: nextSeq(sessionId),
          ts: Date.now(),
          status: 'resolved',
          decision: { option_id: optionId, by: 'remote' },
        });
      }
      reply(conn, id, {});
      if (chosen && endsTheTurn(chosen)) {
        turns.cancel(sessionId);
        interruptTurn(sessionId);
        drainQueue(sessionId);
        return;
      }
      // Each agent has words of its own for no, and all of them draw it as the dangerous one.
      const allowed = chosen?.style !== 'danger';
      const waited = approval?.kind === 'approval' && approval.status === 'pending' && !shared;
      if (waited && !turns.decided(sessionId, requestId, allowed)) {
        // One the session held when the mock started, which no scripted turn waits at.
        const turnId = session?.turn?.turn_id ?? `turn-${requestId}`;
        const waits = waitsAtCard(state.events.get(sessionId) ?? []);
        play(sessionId, afterDecision(approval, turnId, allowed, waits), () => drainQueue(sessionId));
      }
      if (shared && session) {
        const steps =
          session.agent === 'codex'
            ? codexSharedAfterApproval(
                sharedNonceOf(sessionId),
                sharedTurnIds.get(sessionId) ?? `shared-${sharedNonceOf(sessionId)}`,
                allowed,
              )
            : sharedAfterApproval(sharedNonceOf(sessionId), allowed);
        play(sessionId, steps, () => flushHeld(sessionId));
      }
      return;
    }

    case 'session.answer': {
      const requestId = String(frame.request_id ?? '');
      const answers = (frame.answers ?? {}) as QuestionAnswers;
      const all = state.events.get(sessionId) ?? [];
      const question = [...all]
        .reverse()
        .find((e) => e.kind === 'question' && e.request_id === requestId);
      if (question && question.kind === 'question') {
        // A20: the block resolves naming whoever answered it.
        emit(sessionId, {
          ...question,
          seq: nextSeq(sessionId),
          ts: Date.now(),
          status: 'resolved',
          answers,
          by: 'remote',
        });
      }
      reply(conn, id, {});
      if (question?.kind !== 'question' || turns.answered(sessionId, requestId)) return;
      // The one the session held when the mock started, which no scripted turn waits at: it stops waiting.
      if (findSession(sessionId)?.state === 'needs_input') {
        emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'status', state: 'idle' });
        drainQueue(sessionId);
      }
      return;
    }

    case 'session.set': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      // A10/A11/A40 §6.3: on a shared session a setting is the device's only
      // when the attachment carries that very key; the rest stay the
      // terminal's, and an app that asks for one anyway is told so.
      if (lockedKeys(session, agentFor(session), frame).length > 0) {
        return replyError(conn, id, 'unsupported', 'change it in the terminal');
      }
      // A21: a tier the agent does not list is a bad request, and null is the
      // standard speed rather than a missing value.
      if ('speed' in frame) {
        const speed = frame.speed;
        const tiers = agentFor(session)?.speeds ?? [];
        if (speed !== null && !tiers.some((tier) => tier.id === speed)) {
          return replyError(conn, id, 'bad_request', 'unknown speed tier');
        }
      }
      // A55: the name is read and refused before anything is applied, so a
      // refused name leaves the settings that came with it unapplied too.
      const plan = planRename(session, agentFor(session), frame, state.sessions);
      if (plan.outcome === 'refused') {
        return replyError(conn, id, plan.refusal.code, plan.refusal.message);
      }
      const title = plan.outcome === 'rename' ? plan.title : undefined;
      // A40, A55: a setting or a name the device has to type lands when the
      // terminal has taken it. A busy terminal was refused above for a name; a
      // setting goes in during a turn too (A79), but not past an open prompt.
      // Nothing is queued.
      if (
        typedSession(session, agentFor(session)) &&
        (settingKeys(frame).length > 0 || title !== undefined)
      ) {
        if (promptOnScreen(session)) return replyError(conn, id, 'conflict', ANSWER_THE_PROMPT);
        setTimeout(() => applySet(conn, id, sessionId, frame, title), TYPING_MS);
        return;
      }
      applySet(conn, id, sessionId, frame, title);
      return;
    }

    case 'session.queue_remove': {
      const queuedId = String(frame.queued_id ?? '');
      const held = state.held.get(sessionId) ?? [];
      const queue = state.queues.get(sessionId) ?? [];
      // A43: what the device answers for a message it no longer holds — it
      // took it first — and why an edit then opens nothing.
      if (!held.some((h) => h.queued_id === queuedId) && !queue.some((q) => q.id === queuedId)) {
        return replyError(conn, id, 'not_found', 'that message is not queued');
      }
      state.held.set(sessionId, held.filter((h) => h.queued_id !== queuedId));
      state.waiting.delete(queuedId);
      const pending = queue.filter((q) => q.id !== queuedId);
      emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'queue', pending });
      reply(conn, id, {});
      return;
    }

    // A35 §6.3: the person moves the resume the device scheduled, or removes
    // it. Both answer with the session, and each step is a row of the timeline.
    case 'session.resume_set': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      if (session.turn !== null) return replyError(conn, id, 'conflict', 'a turn is running');
      if (session.control === 'terminal') {
        return replyError(conn, id, 'conflict', 'controlled by terminal');
      }
      const at = typeof frame.at === 'number' ? frame.at : 0;
      const now = Date.now();
      if (at < now + 60_000 || at > now + 8 * 24 * 3_600_000) {
        return replyError(conn, id, 'bad_request', 'at is outside the allowed window');
      }
      const moved = session.resume != null;
      session.resume = {
        at,
        estimated: false,
        attempts: session.resume?.attempts ?? 0,
        ...(session.resume?.window_minutes !== undefined
          ? { window_minutes: session.resume.window_minutes }
          : {}),
      };
      broadcast({ type: 'session.updated', session });
      emit(sessionId, {
        seq: nextSeq(sessionId),
        ts: now,
        kind: 'resume',
        status: moved ? 'rescheduled' : 'scheduled',
        at,
        estimated: false,
      });
      reply(conn, id, { session });
      return;
    }

    case 'session.resume_cancel': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      if (session.resume != null) {
        session.resume = null;
        broadcast({ type: 'session.updated', session });
        emit(sessionId, {
          seq: nextSeq(sessionId),
          ts: Date.now(),
          kind: 'resume',
          status: 'cancelled',
          reason: 'you cancelled it',
        });
      }
      reply(conn, id, { session });
      return;
    }

    case 'session.takeover': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      // A10 §6.3: there is nothing to take over — the device is already attached.
      if (session.control === 'shared') return replyError(conn, id, 'conflict', 'already attached');
      session.control = 'remote';
      // A47: a terminal turn the takeover ended is a turn that ended.
      moveState(session, 'idle');
      broadcast({ type: 'session.updated', session });
      // A10 §6.5: apps learn a new owner from `meta.control`; `status` follows
      // only because taking over also moves the session to `idle`.
      emit(sessionId, {
        seq: nextSeq(sessionId),
        ts: Date.now(),
        kind: 'meta',
        control: 'remote',
      });
      emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'status', state: 'idle' });
      emit(sessionId, {
        seq: nextSeq(sessionId),
        ts: Date.now(),
        kind: 'notice',
        level: 'info',
        text: 'You took over this session from the terminal.',
      });
      reply(conn, id, { session });
      return;
    }

    case 'session.archive': {
      const session = findSession(sessionId);
      if (!session) return replyError(conn, id, 'not_found', 'no such session');
      // A39: `archived: true` closes the session; `archived: false` only
      // clears the flag, which is what the device does with it.
      if (!frame.archived) {
        session.archived = false;
        broadcast({ type: 'session.updated', session });
        reply(conn, id, { session });
        return;
      }
      // A61: a terminal holds it, so its agent is quit there first.
      if (session.control === 'terminal' || session.control === 'shared') {
        const plan = planTerminalClose(session, agentFor(session));
        setTimeout(() => {
          if (plan.outcome === 'refused') {
            replyError(conn, id, plan.refusal.code, plan.refusal.message);
            return;
          }
          closeSession(session, () => reply(conn, id, { session }));
        }, plan.afterMs);
        return;
      }
      closeSession(session, () => reply(conn, id, { session }));
      return;
    }

    case 'session.delete': {
      const deviceId = findSession(sessionId)?.device_id ?? '';
      dropSessions((s) => s.session_id === sessionId);
      forgetBoard(sessionId);
      broadcast({ type: 'session.removed', session_id: sessionId, device_id: deviceId });
      reply(conn, id, {});
      return;
    }

    // A81: what the agent has on the computer, in the list or not, a page at a time.
    case 'device.sessions': {
      const { agent, past } = pastOf(frame);
      if (!agent) return replyError(conn, id, 'not_found', 'no such device or agent');
      if (past === null) return replyError(conn, id, 'unsupported', 'this agent lists no past sessions');
      const page = pastPage(past, frame);
      setTimeout(() => {
        if (page) reply(conn, id, page);
        else replyError(conn, id, 'bad_request', 'this cursor is not one of the device');
      }, PAST_MS);
      return;
    }

    // A81: idempotent, and an archived one comes out of the archive.
    case 'session.open': {
      const { agent, past } = pastOf(frame);
      const asked = past?.find((session) => session.session_id === sessionId);
      if (!agent || !asked) return replyError(conn, id, 'not_found', 'no such session');
      setTimeout(() => {
        const session = findSession(sessionId) ?? bringBack(String(frame.device_id), agent, asked);
        session.archived = false;
        broadcast({ type: 'session.updated', session });
        reply(conn, id, { session });
      }, PAST_MS);
      return;
    }

    case 'device.dirs': {
      const deviceId = String(frame.device_id ?? '');
      const home = HOME[deviceId] ?? '/home/user';
      const path = typeof frame.path === 'string' && frame.path.length > 0 ? frame.path : home;
      reply(conn, id, {
        path,
        parent: path === '/' ? null : path.slice(0, path.lastIndexOf('/')) || '/',
        entries: dirEntries(path, home),
        recent: recentDirs,
      });
      return;
    }

    // A78: a file on its way, ahead of the message that names it.
    case 'device.upload': {
      const taken = state.uploads.take(frame as unknown as Piece);
      setTimeout(() => {
        if ('error' in taken) replyError(conn, id, taken.error.code, taken.error.message);
        else reply(conn, id, taken);
      }, PIECE_MS);
      return;
    }

    case 'device.upload_cancel': {
      state.uploads.cancel(frame as unknown as Piece);
      reply(conn, id, {});
      return;
    }

    // A37: one directory, inside one the device listed, answered with the new
    // directory's own listing so the picker can stand in it and choose it.
    case 'device.mkdir': {
      const deviceId = String(frame.device_id ?? '');
      const home = HOME[deviceId] ?? '/home/user';
      const made = makeDir(String(frame.path ?? ''), home, String(frame.name ?? ''));
      if ('error' in made) return replyError(conn, id, made.error.code, made.error.message);
      reply(conn, id, { ...made, recent: recentDirs });
      return;
    }

    case 'device.git': {
      const repository = repositoryAt(String(frame.device_id ?? ''), String(frame.path ?? ''));
      reply(conn, id, repository ? { is_repo: true, ...repository, ahead: 0, behind: 0 } : { is_repo: false });
      return;
    }

    // A33: the one frame that carries the quota windows. The device reads them
    // one network or daemon call at a time, so the reply lands a moment after
    // the page opens and its "Checking…" state is really seen.
    case 'device.agents': {
      const device = state.devices.find((d) => d.device_id === String(frame.device_id ?? ''));
      if (!device) return replyError(conn, id, 'not_found', 'no such device');
      const fresh = deviceAgents[device.device_id] ?? device.agents;
      setTimeout(() => reply(conn, id, { agents: fresh }), 900);
      return;
    }

    // A22: the device takes the update, restarts, and comes back on the new
    // build a few seconds later, which is what a real `hello` would report.
    case 'device.update': {
      const device = state.devices.find((d) => d.device_id === String(frame.device_id ?? ''));
      if (!device) return replyError(conn, id, 'not_found', 'no such device');
      const build = String(frame.build ?? '');
      if (device.client_build === build) {
        return replyError(conn, id, 'conflict', 'already on this build');
      }
      reply(conn, id, { accepted: true, from: device.client_build ?? null });
      device.update_state = 'updating';
      device.update_message = null;
      broadcast({ type: 'device.updated', device });
      setTimeout(() => {
        device.client_build = build;
        device.client_version = CLIENT_VERSION;
        device.update_state = 'idle';
        device.update_message = null;
        broadcast({ type: 'device.updated', device });
      }, 6_000);
      return;
    }

    // A38 §7.3: the person's login shell in a pseudo-terminal, streamed to the
    // one connection that asked for it and to nobody else.
    case 'terminal.open': {
      const device = state.devices.find((d) => d.device_id === deviceId);
      if (!device) return replyError(conn, id, 'not_found', 'no such device');
      if (device.terminal !== true) {
        return replyError(conn, id, 'unsupported', 'this device offers no terminal');
      }
      const cols = extent(frame.cols, 500);
      const rows = extent(frame.rows, 200);
      if (cols === null || rows === null) return replyError(conn, id, 'bad_request', 'bad size');
      const running = [...state.terminals.values()].filter(
        (shell) => shell.deviceId === deviceId && shell.running,
      );
      if (running.length >= MAX_TERMINALS) {
        return replyError(conn, id, 'conflict', 'this device already runs four terminals');
      }
      const terminalId = randomUUID();
      const shell = new FakeShell(deviceId, promptFor(device), cols, rows);
      state.terminals.set(terminalId, shell);
      conn.terminals.add(terminalId);
      shell.attach(sinkFor(conn, deviceId, terminalId));
      reply(conn, id, { terminal_id: terminalId });
      shell.greet();
      return;
    }

    case 'terminal.input': {
      const shell = terminalOf(conn, frame);
      if (!shell) return replyError(conn, id, 'not_found', 'no such terminal');
      const data = String(frame.data ?? '');
      if (Buffer.byteLength(data, 'base64') > 64 * 1024) {
        return replyError(conn, id, 'too_large', 'at most 64 KiB per write');
      }
      reply(conn, id, {});
      shell.input(data);
      return;
    }

    case 'terminal.resize': {
      const shell = terminalOf(conn, frame);
      if (!shell) return replyError(conn, id, 'not_found', 'no such terminal');
      const cols = extent(frame.cols, 500);
      const rows = extent(frame.rows, 200);
      if (cols === null || rows === null) return replyError(conn, id, 'bad_request', 'bad size');
      shell.resize(cols, rows);
      reply(conn, id, {});
      return;
    }

    // §7.3: output moves to this connection, with the screen it was left on.
    case 'terminal.attach': {
      const terminalId = String(frame.terminal_id ?? '');
      const shell = state.terminals.get(terminalId);
      if (!shell || shell.deviceId !== deviceId || !shell.running) {
        return replyError(conn, id, 'not_found', 'no such terminal');
      }
      const timer = state.detached.get(terminalId);
      if (timer) clearTimeout(timer);
      state.detached.delete(terminalId);
      for (const other of conns) other.terminals.delete(terminalId);
      conn.terminals.add(terminalId);
      shell.attach(sinkFor(conn, deviceId, terminalId));
      reply(conn, id, {
        terminal_id: terminalId,
        cols: shell.cols,
        rows: shell.rows,
        scrollback: shell.scrollback,
      });
      return;
    }

    // §7.3: ends the shell, and says so again when it was already gone.
    case 'terminal.close': {
      const shell = state.terminals.get(String(frame.terminal_id ?? ''));
      reply(conn, id, {});
      shell?.close(0);
      return;
    }

    default:
      replyError(conn, id, 'unsupported', `mock has no handler for ${type}`);
  }
}

/**
 * PROTOCOL-FROZEN §8: ascending by `seq`, the latest event per block plus the
 * turn markers, notices, errors and the latest `todos` snapshot. Never streaming
 * deltas, never `status` / `meta` / `queue`.
 */
function historyEvents(all: readonly SessionEvent[], beforeSeq: number): SessionEvent[] {
  const candidates = all
    .filter((e) => e.seq < beforeSeq)
    .filter((e) => !['status', 'meta', 'queue'].includes(e.kind))
    .filter((e) => !('delta' in e && e.delta !== undefined));

  const latestByBlock = new Map<string, SessionEvent>();
  let latestTodos: SessionEvent | undefined;
  const rest: SessionEvent[] = [];
  for (const event of candidates) {
    const blockId = blockIdOf(event);
    if (blockId) latestByBlock.set(blockId, event);
    else if (event.kind === 'todos') latestTodos = event;
    else rest.push(event);
  }

  const out = [...latestByBlock.values(), ...rest];
  if (latestTodos) out.push(latestTodos);
  return out.sort((a, b) => a.seq - b.seq);
}

/* ----------------------------------------------- A40 settings and commands */

/**
 * Apply what `session.set` asked for, answer with the session, and publish the
 * settings as `meta` (5.11) so a second app on it sees the change without
 * asking. For a typed session this runs once the terminal has taken it.
 *
 * A55: `title` is the name the agent will hold, which `planRename` already
 * normalised and may have suffixed; it is applied last, after the settings. A
 * name is the user's and moves nothing in the list, so it neither touches
 * `updated_at` nor travels as a `meta` event (which would).
 */
function applySet(
  conn: AppConn,
  id: unknown,
  sessionId: string,
  frame: Record<string, unknown>,
  title?: string,
): void {
  const session = findSession(sessionId);
  if (!session) return replyError(conn, id, 'not_found', 'no such session');
  const setsSettings = settingKeys(frame).length > 0;
  const setsSpeed = 'speed' in frame;
  if (setsSpeed) session.speed = frame.speed as string | null;
  if (typeof frame.model === 'string') session.model = frame.model;
  if (typeof frame.permission_mode === 'string') session.permission_mode = frame.permission_mode;
  if (typeof frame.effort === 'string') session.effort = frame.effort;
  if (setsSettings) session.updated_at = Date.now();
  if (title !== undefined) session.title = title;
  broadcast({ type: 'session.updated', session });
  reply(conn, id, { session });
  if (!setsSettings) return;
  emit(sessionId, {
    seq: nextSeq(sessionId),
    ts: Date.now(),
    kind: 'meta',
    ...(typeof frame.model === 'string' ? { model: frame.model } : {}),
    ...(typeof frame.permission_mode === 'string'
      ? { permission_mode: frame.permission_mode }
      : {}),
    ...(typeof frame.effort === 'string' ? { effort: frame.effort } : {}),
    ...(setsSpeed ? { speed: session.speed ?? null } : {}),
  });
}

/* --------------------------------------------------- A10/A11 shared sessions */

const sharedNonces = new Map<string, string>();
const sharedTurnIds = new Map<string, string>();
const sharedApprovalShown = new Set<string>();

const sharedNonceOf = (sessionId: string): string => sharedNonces.get(sessionId) ?? '0';

/**
 * `session.send` on a session the device is attached to (A10 §6.3, A11
 * clarification 1). Idle injects at once. On a running turn, `auto` steers
 * when the agent can steer, `interrupt` ends the turn and starts a new one,
 * and anything else is held until the terminal turn finishes. A command's line
 * runs the command where a message would begin a turn, and never steers (A85).
 */
function sharedSend(
  conn: AppConn,
  id: unknown,
  session: Session,
  frame: Record<string, unknown>,
  queueTs: number | undefined,
  line: CommandLine | null,
): void {
  const sessionId = session.session_id;
  const agent = agentFor(session);
  const attachments = Array.isArray(frame.attachments) ? frame.attachments : [];
  // A11 §4.2: the daemon takes image inputs; A49: the Claude channel and Grok's
  // leader take files the prompt names. An agent that does not say so takes none.
  if (attachments.length > 0 && agent?.shared_attachments !== true) {
    return replyError(conn, id, 'unsupported', 'attachments cannot be delivered to a terminal session');
  }
  if (state.uploads.claim(session.device_id, attachments) === null) {
    return replyError(conn, id, 'not_found', 'a file is not on this computer');
  }
  const text = String(frame.text ?? '');
  const mode = String(frame.mode ?? 'auto');
  // A12: the request id is the block id the app already rendered under.
  const blockId = String(id);
  const busy =
    session.state === 'running' ||
    session.state === 'needs_approval' ||
    session.state === 'needs_input';
  const begin = () => {
    replySend(conn, id, sessionId, { accepted: 'sent' });
    afterEcho(() => {
      if (line) return runCommand(session, line, blockId);
      emitUserMessage(sessionId, blockId, text);
      playShared(sessionId, text, false);
    });
  };

  // A85: a command that is for the queue goes by it all the same, and is answered before its turn comes.
  const goesByTheQueue = line !== null && mode === 'queue';
  if (!busy && !goesByTheQueue) return begin();

  // A11 clarification 1: `auto` on a running thread steers when the agent can.
  if (mode === 'auto' && !line && agent?.capabilities.includes('steer')) {
    replySend(conn, id, sessionId, { accepted: 'steered' });
    afterEcho(() => {
      emitUserMessage(sessionId, blockId, text);
      playShared(sessionId, text, true);
    });
    return;
  }

  // A11 clarification 1: `interrupt` needs the same attachment as `session.stop`.
  if (mode === 'interrupt') {
    if (agent?.shared_interrupt !== true) {
      return replyError(conn, id, 'unsupported', 'stop it in the terminal');
    }
    // A85: a command presses the Escape of Stop, and is refused where Stop is.
    const refused = line && refusesEscape(session, agent);
    if (refused) return replyError(conn, id, 'conflict', refused);
    // Nothing of the turn arrives once the next thing has started.
    turns.cancel(sessionId);
    interruptTurn(sessionId);
    return begin();
  }

  const queuedId = String(id);
  // A43: held in `ts` order, the order the CLI will be given them in.
  const held = state.held.get(sessionId) ?? [];
  const ts = heldTs(held, queueTs, Date.now());
  state.held.set(sessionId, hold(held, { block_id: blockId, text, queued_id: queuedId, ts, line }));
  replySend(conn, id, sessionId, { accepted: 'queued', queued_id: queuedId });
  // A19: a held message is a queue entry and nothing else. Its block appears
  // when the CLI takes it, after the output of the turn it waited for.
  afterEcho(() => {
    const entry = { id: queuedId, text, ts, ...filesField(frame.attachments) };
    const pending = hold(state.queues.get(sessionId) ?? [], entry);
    emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'queue', pending });
    if (!busy) flushHeld(sessionId);
  });
}

/** What a device costs to answer: the reply is instant, the echo is not. */
function afterEcho(run: () => void): void {
  setTimeout(run, ECHO_DELAY_MS);
}

/** A19: a message an app sent into a shared session, once the CLI took it. */
function emitUserMessage(sessionId: string, blockId: string, text: string): void {
  emit(sessionId, {
    seq: nextSeq(sessionId),
    ts: Date.now(),
    kind: 'user_message',
    block_id: blockId,
    source: 'remote',
    text,
    delivery: 'delivered',
  });
}

function playShared(sessionId: string, text: string, steered: boolean): void {
  const session = findSession(sessionId);
  const nonce = String(Date.now()).slice(-6);
  sharedNonces.set(sessionId, nonce);
  const withApproval = !sharedApprovalShown.has(sessionId);
  sharedApprovalShown.add(sessionId);
  // Steering joins the live turn; anything else opens a new one.
  const turnId = (steered ? session?.turn?.turn_id : null) ?? `shared-${nonce}`;
  sharedTurnIds.set(sessionId, turnId);
  const steps =
    session?.agent === 'codex'
      ? codexSharedTurn(text, nonce, { turnId, steered, withApproval })
      : sharedTurn(text, nonce, withApproval);
  play(sessionId, steps, withApproval ? undefined : () => flushHeld(sessionId));
}

/**
 * The terminal is idle: inject what is held, replacing each block with
 * `delivery: "delivered"` under its original `block_id`. A command goes alone,
 * and what stands behind it waits for it (A85).
 */
function flushHeld(sessionId: string): void {
  const session = findSession(sessionId);
  const [taken, left] = takenNext(state.held.get(sessionId) ?? []);
  const last = taken.at(-1);
  if (!session || !last) return;
  state.held.set(sessionId, left);
  const { line } = last;
  if (!line) for (const item of taken) emitUserMessage(sessionId, item.block_id, item.text);
  const waits = new Set(left.map((item) => item.queued_id));
  const pending = (state.queues.get(sessionId) ?? []).filter((entry) => waits.has(entry.id));
  emit(sessionId, { seq: nextSeq(sessionId), ts: Date.now(), kind: 'queue', pending });
  if (line) runCommand(session, line, last.block_id);
  else setTimeout(() => playShared(sessionId, last.text, false), 500);
}

let demoStarted = false;

function maybeStartDemoTurn(): void {
  if (demoStarted) return;
  demoStarted = true;
  const prompt = 'test_refresh_flow fails ~1 in 5 on CI, never locally. Find the race and fix it.';
  // A device-minted block id, the way a pre-A12 device or a terminal sends one.
  later('ses-flaky', 600, () => playRemote('ses-flaky', { text: prompt }));
}

/* ---------------------------------------------------------------- ws/stt */

function onSttSocket(socket: WebSocket, account: Account | undefined, partials: boolean): void {
  transcribe(socket, { username: account?.username ?? '', partials, script: speech });
}

server.listen(PORT, '127.0.0.1', () => {
  console.log(`mock gateway listening on http://127.0.0.1:${PORT}`);
  console.log(`  admin / ${PASSWORD} — two devices, five sessions, the Users screen`);
  console.log(`  ${MEMBER_USERNAME} / ${MEMBER_PASSWORD} — a member: no devices, no Users screen`);
});
