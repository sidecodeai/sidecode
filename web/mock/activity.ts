/**
 * A73 — the line a list draws under a session's title: the step the agent is
 * on, what it waits for, or how its last turn ended (PROTOCOL §4.4). It is read
 * from the session's events and sent the way the gateway does both
 * (`gateway/rc_gateway/activity/`), so what `npm run dev:mock` shows is what a
 * gateway would: laid over every summary, and in a `session.activity` frame of
 * its own, at once when the agent asks or its turn ends and otherwise at most
 * every two seconds, the last change always. `server.ts` sends the frames.
 */
import type {
  ApprovalEvent,
  AssistantTextEvent,
  QuestionEvent,
  Session,
  SessionActivity,
  SessionEvent,
  SessionState,
  StatusEvent,
  ToolCallEvent,
  TurnCompletedEvent,
} from '../src/protocol/types';
import { firstLine, replyText, stepText } from './activityText';

/** The states of a session with no turn under way and nothing wrong. */
const RESTING: ReadonlySet<SessionState> = new Set(['idle', 'readonly', 'stopped']);

/** A line has a `text` only when there is something to say. */
const worded = (line: SessionActivity, text: string): SessionActivity =>
  text === '' ? line : { ...line, text };

/** A command goes by what the agent wrote it is for, where it did, and any other call by its title. */
function stepOf({ tool_kind: kind = 'other', title, input }: ToolCallEvent, at: number): SessionActivity {
  const step: SessionActivity = { kind: 'step', tool_kind: kind, at };
  const wrote = kind === 'shell' ? input?.description : undefined;
  const purpose = typeof wrote === 'string' ? firstLine(wrote) : '';
  return purpose === '' ? worded(step, stepText(kind, title)) : { ...step, text: purpose, described: true };
}

/** One session's line, read from its events in the order they come. */
class SessionReader {
  line: SessionActivity | null = null;
  /** True before the first event too, which may come from the middle of a turn. */
  private working = true;
  /** Approvals and questions that wait, and calls that run, each by its id, the oldest first. */
  private readonly requests = new Map<string, SessionActivity>();
  private readonly calls = new Map<string, SessionActivity>();
  private writing: SessionActivity | null = null;
  private outcome: SessionActivity | null = null;
  private reply = '';
  private error = '';

  /** Reads the next event and says whether the line is another one now. */
  read(event: SessionEvent): boolean {
    // A sub-agent's events are passed over: the call that started it is the step.
    if (event.parent_block_id !== undefined || !this.take(event)) return false;
    const before = JSON.stringify(this.line);
    this.line = this.current(event.ts);
    return JSON.stringify(this.line) !== before;
  }

  /** Notes what an event tells, and says whether it tells anything. */
  private take(event: SessionEvent): boolean {
    switch (event.kind) {
      case 'turn_started':
        this.startTurn();
        return true;
      case 'turn_completed':
        this.completeTurn(event);
        return true;
      case 'status':
        this.changeState(event);
        return true;
      case 'thinking':
        this.writing = null;
        return true;
      case 'assistant_text':
        this.hear(event);
        return true;
      case 'tool_call':
        this.follow(event);
        return true;
      case 'approval':
      case 'question':
        this.ask(event);
        return true;
      case 'error':
        // Why the turn that is about to end failed. Until it ends, it shows nothing.
        // One that names a block is that block's, a message that was not delivered say.
        if (event.block_id === undefined) this.error = firstLine(event.message) || this.error;
        return false;
      default:
        return false;
    }
  }

  private startTurn(): void {
    this.forgetTurn();
    this.working = true;
    this.line = null;
  }

  private completeTurn(event: TurnCompletedEvent): void {
    if (event.limit) {
      this.end({ kind: 'limit', resets_at: event.limit.resets_at, at: event.ts });
    } else if (event.stop_reason === 'error') {
      this.fail(this.error, event.ts);
    } else {
      this.endQuietly(event.ts);
    }
  }

  private changeState(event: StatusEvent): void {
    if (event.state === 'running') this.working = true;
    else if (RESTING.has(event.state)) this.endQuietly(event.ts);
    else if (event.state === 'error') this.fail(this.error || firstLine(event.detail ?? ''), event.ts);
  }

  private hear(event: AssistantTextEvent): void {
    if (event.done) {
      this.writing = null;
      this.reply = replyText(event.text ?? '') || this.reply;
    } else {
      this.working = true;
      this.writing ??= { kind: 'write', at: event.ts };
    }
  }

  private follow(event: ToolCallEvent): void {
    if (event.status !== 'running') {
      this.calls.delete(event.block_id);
      return;
    }
    const held = this.calls.get(event.block_id);
    if (!held) this.writing = null;
    this.working = true;
    this.calls.set(event.block_id, stepOf(event, held?.at ?? event.started_at ?? event.ts));
  }

  private ask(event: ApprovalEvent | QuestionEvent): void {
    if (event.status !== 'pending') {
      this.requests.delete(event.request_id);
      return;
    }
    const at = this.requests.get(event.request_id)?.at ?? event.ts;
    if (event.kind === 'question') {
      const prompt = event.questions[0]?.prompt ?? '';
      this.requests.set(event.request_id, worded({ kind: 'ask', at }, firstLine(prompt)));
      return;
    }
    const kind = event.tool_kind ?? 'other';
    const text = firstLine(event.reason ?? '') || stepText(kind, event.title);
    this.requests.set(event.request_id, worded({ kind: 'ask', tool_kind: kind, at }, text));
  }

  /** The turn ended with nothing wrong, and what was last said in it is what is left. */
  private endQuietly(at: number): void {
    if (this.working) this.end(this.reply === '' ? null : { kind: 'reply', text: this.reply, at });
  }

  private fail(text: string, at: number): void {
    // A second word on the same end that says less than the first adds nothing.
    if (!this.working && text === '' && this.outcome?.kind === 'failed') return;
    this.end(worded({ kind: 'failed', at }, text));
  }

  private end(outcome: SessionActivity | null): void {
    this.forgetTurn();
    this.working = false;
    this.outcome = outcome;
  }

  private forgetTurn(): void {
    this.requests.clear();
    this.calls.clear();
    this.writing = null;
    this.reply = '';
    this.error = '';
  }

  private current(at: number): SessionActivity | null {
    const [asked] = this.requests.values();
    if (asked) return asked;
    if (!this.working) return this.outcome;
    const step = this.writing ?? [...this.calls.values()].at(-1);
    return step ?? (this.line?.kind === 'think' ? this.line : { kind: 'think', at });
  }
}

/** The kinds that follow each other every few moments of a turn, sent at a pace. */
const PACED: ReadonlySet<SessionActivity['kind']> = new Set(['step', 'think', 'write']);

/** The least time between two frames about one session's steps, thinking and writing. */
export const PACE_MS = 2_000;

/** How long such a change waits for the next, which often follows within moments. */
export const SETTLE_MS = 200;

interface Entry {
  reader: SessionReader;
  /** The line changed and no frame has said so. */
  owed: boolean;
  /** When the next paced change may go out. */
  nextAt: number;
  timer: ReturnType<typeof setTimeout> | null;
}

export interface ActivityFeed {
  /** What the gateway read before anybody looked: a line, and no frame. */
  seed: (session: Session, history: readonly SessionEvent[]) => void;
  /** The session's next event. It leaves the line on the session, and a frame follows a change. */
  read: (session: Session, event: SessionEvent) => void;
  /** The session was closed or deleted, and its line goes with it. */
  forget: (session: Session) => void;
}

function lay(session: Session, line: SessionActivity | null): void {
  if (line) session.activity = line;
  else delete session.activity;
}

/** `send` tells the account's apps the line a session has now. */
export function activityFeed(send: (session: Session) => void): ActivityFeed {
  const entries = new WeakMap<Session, Entry>();

  const entryOf = (session: Session): Entry => {
    const known = entries.get(session);
    if (known) return known;
    const entry: Entry = { reader: new SessionReader(), owed: false, nextAt: 0, timer: null };
    entries.set(session, entry);
    return entry;
  };

  const deliver = (session: Session, entry: Entry): void => {
    entry.owed = false;
    send(session);
  };

  const keepPace = (session: Session, entry: Entry): void => {
    entry.timer ??= setTimeout(
      () => {
        entry.timer = null;
        if (!entry.owed) return;
        entry.nextAt = Date.now() + PACE_MS;
        deliver(session, entry);
      },
      Math.max(SETTLE_MS, entry.nextAt - Date.now()),
    );
  };

  return {
    seed: (session, history) => {
      if (session.archived) return;
      const { reader } = entryOf(session);
      for (const event of history) reader.read(event);
      // A history has no `status`, so the summary says how the session stands.
      reader.read({
        seq: session.last_seq,
        ts: session.updated_at,
        kind: 'status',
        state: session.state,
        ...(session.state_detail === null ? {} : { detail: session.state_detail }),
      });
      lay(session, reader.line);
    },

    read: (session, event) => {
      if (session.archived) return;
      const entry = entryOf(session);
      if (!entry.reader.read(event)) return;
      const { line } = entry.reader;
      lay(session, line);
      entry.owed = true;
      if (line && PACED.has(line.kind)) keepPace(session, entry);
      else deliver(session, entry);
    },

    forget: (session) => {
      const timer = entries.get(session)?.timer;
      if (timer) clearTimeout(timer);
      entries.delete(session);
      lay(session, null);
    },
  };
}
