/**
 * Per-session chat state: timeline, todos, queue, usage and the request actions
 * a session view needs. Live frames arrive through `ingestEvent`.
 *
 * State-only events never become timeline rows. Replayed events restore chat
 * details, while subscribe summaries and live frames own the current session
 * state (PROTOCOL-FROZEN.md §8 and amendment A6).
 */
import { create } from 'zustand';
import { isAtHand } from '../features/chat/attachments';
import { base64Size } from '../lib/base64';
import { NotBrought, errorText } from '../lib/errors';
import { requestId } from '../lib/ids';
import { rpc, getSocket } from '../lib/gateway';
import { noConnection, RequestError } from '../lib/ws';
import { strings } from '../strings';
import type { SendMode, SendResult } from '../protocol/frames';
import type {
  Attachment,
  OutgoingAttachment,
  QuestionAnswers,
  QueuedMessage,
  SessionEvent,
  TodoItem,
  Usage,
} from '../protocol/types';
import { foldChat, foldLate, foldPage, foldSession } from './chatFold';
import { dropFromQueue, moveToQueue } from './chatQueue';
import {
  REPAIR_PAGES,
  absorbMissed,
  adopt,
  foldSubscribe,
  isStale,
  owedAfterSubscribe,
  reopen,
  restart,
} from './chatSync';
import {
  addOptimistic,
  applyEvent,
  beginRepair,
  coverThrough,
  emptyTimeline,
  hasGap,
  markAccepted,
  mergeHistory,
  mergeNewestPage,
  removeOptimistic,
  reopenGap,
  replaceBlock,
  type TimelineState,
} from './timeline';
import { useCommands } from './commands';
import { useSessions, sessionKey, type SessionKey } from './sessions';
import { unanswered, useOutbox, waitsForFiles, type PendingSend, type SentFile } from './outbox';
import { bringFiles, letGo, useUploads } from './uploads';

const HISTORY_PAGE = 200;

/**
 * A60: every page of the transcript is asked for brief. A tool call's output and
 * patch are what makes a page heavy, and nobody reads them until the row is
 * opened, which fetches the whole block (`expandBlock`). A device from before
 * A60 answers in full, and the rows draw that as they always did.
 */
const historyPage = (sessionId: string) => ({
  session_id: sessionId,
  limit: HISTORY_PAGE,
  brief: true,
});

/**
 * How many closed conversations keep their transcript. A tab left open all day
 * used to hold every session it had ever visited, timeline and all; the ones
 * the reader is moving between are worth keeping, the rest are a page of
 * history away. The current conversation is never among them: `close` runs on
 * a reconnect too, and evicting it there would blank the screen.
 */
const KEEP_CLOSED = 3;

export interface ChatSession {
  key: string;
  deviceId: string;
  sessionId: string;
  timeline: TimelineState;
  todos: TodoItem[];
  /** The `seq` of the todos snapshot held: a snapshot not newer than it is stale. */
  todosSeq: number;
  /**
   * What waits: the device's last snapshot, with what its answers and the
   * messages themselves have said since (`chatQueue.ts`).
   */
  queue: QueuedMessage[];
  /**
   * The `seq` of the queue snapshot held. History never carries a queue event
   * (PROTOCOL 6.4), so the timeline's cursor can pass one that is still on its
   * way; it is judged by this instead.
   */
  queueSeq: number;
  usage: Usage | null;
  /**
   * Where this open's `session.subscribe` stands. `close` puts it back to
   * `pending`, so a conversation opened again is not taken for current before
   * its own subscribe has answered (the opening is placed only then), and a
   * newest page that reads well never clears the failure of a subscribe.
   */
  subscription: 'pending' | 'live' | 'failed';
  historyLoading: boolean;
  historyHasMore: boolean;
  /**
   * Whether the newest page of history has been read. Until then an empty
   * timeline says nothing about the conversation, and a failure to read it is
   * the one the reader is told about.
   */
  historyLoaded: boolean;
  /**
   * How many pages of history were asked for since the rows were started, the
   * newest included. An open looks for its anchor in no more than three
   * (`docs/DESIGN.md` § "Reading position"), and a page that failed counts, so
   * a device that cannot answer is not asked for ever.
   */
  pagesAsked: number;
  /**
   * Whether a repair is asking the device for what the transcript missed. A
   * conversation with no rows is not known to be empty while it runs.
   */
  repairing: boolean;
  /**
   * How many times the rows were started again from the newest page. A page read
   * that began in an earlier generation belongs to rows that are gone, and its
   * answer is dropped.
   */
  generation: number;
  /**
   * Why the latest state of the conversation could not be read — the subscribe,
   * its newest page or the repair of a gap failed — in the app's words, or null.
   * An older page that fails is not reported: scrolling up asks for it again.
   */
  error: string | null;
  /**
   * When the view was left, as a monotonic stamp rather than a clock: several
   * conversations can be left inside one millisecond, and the order they were
   * left in is what decides which ones stay.
   */
  closedSeq: number | null;
}

function blank(deviceId: string, sessionId: string): ChatSession {
  return {
    key: sessionKey(deviceId, sessionId),
    deviceId,
    sessionId,
    timeline: emptyTimeline(),
    todos: [],
    todosSeq: 0,
    queue: [],
    queueSeq: 0,
    usage: null,
    subscription: 'pending',
    historyLoading: false,
    historyHasMore: true,
    historyLoaded: false,
    pagesAsked: 0,
    repairing: false,
    generation: 0,
    error: null,
    closedSeq: null,
  };
}

/**
 * Asks for a hole nobody is fetching: one noticed while a failure held the
 * repair back, or while another repair was under way. A failure waits for its
 * retry rather than being asked again by every event.
 */
function repairIfOpen(get: () => ChatState, key: string): void {
  const chat = get().sessions[key];
  if (chat && hasGap(chat.timeline) && chat.error === null) void get().repair(key);
}

/**
 * Whether the app's own connection is away. What was asked over it got no answer
 * from anyone, so it is no failure of the conversation, which is opened again
 * once the connection is back.
 */
function unconnected(): boolean {
  const state = getSocket()?.state;
  return state === 'connecting' || state === 'reconnecting';
}

/**
 * The session a key names (`sessionKey`), for what the person asks of a conversation. The tab may
 * hold nothing of it: it is opened over a connection only, and let go of when others were left since.
 * So none of that waits for it to be held, and what cannot leave is refused like any other request.
 */
const sessionIdOf = (key: SessionKey): string => key.slice(key.indexOf('/') + 1);
const deviceIdOf = (key: SessionKey): string => key.slice(0, key.indexOf('/'));

/** Bumped by every `close`, so the order conversations were left in is exact. */
let closeTick = 0;
let epoch = 0;

/** The conversations with a repair in flight: a burst of skipped events asks once. */
const repairsInFlight = new Set<string>();

/** The messages being taken out of the line: one that is pressed twice is asked for once. */
const removalsInFlight = new Map<string, Promise<void>>();

/** A78: whether files of a message are on their way, whose row says how far they are and can stop them. */
function isBringing({ timeline }: ChatSession): boolean {
  const { uploads } = useUploads.getState();
  return timeline.optimistic.some(({ id }) => uploads[id] !== undefined);
}

/**
 * Keep the open conversations, those with files on their way and the
 * `KEEP_CLOSED` most recently left ones. The slash-command list of an evicted conversation goes with it: it is the
 * same never-cleared shape, and it is re-fetched the moment one is opened.
 */
function evictClosed(sessions: Record<string, ChatSession>): Record<string, ChatSession> {
  const closed = Object.values(sessions)
    .filter((chat) => chat.closedSeq !== null && !isBringing(chat))
    .sort((a, b) => (b.closedSeq ?? 0) - (a.closedSeq ?? 0));
  if (closed.length <= KEEP_CLOSED) return sessions;
  const next = { ...sessions };
  for (const chat of closed.slice(KEEP_CLOSED)) {
    delete next[chat.key];
    useCommands.getState().clear(chat.sessionId);
  }
  return next;
}

interface ChatState {
  sessions: Record<string, ChatSession>;
  /**
   * Subscribe to a conversation and read what it owes. `fresh` says the person
   * is opening it — from a list, a notification, a link or another
   * conversation — rather than the app subscribing again after a reconnect:
   * only then is a stale copy from an earlier visit read again from the newest
   * page (`docs/WEB.md` § "Opening a conversation").
   */
  open: (deviceId: string, sessionId: string, options?: { fresh?: boolean }) => void;
  close: (deviceId: string, sessionId: string) => void;
  ingestEvent: (sessionId: string, event: SessionEvent, deviceId?: string) => void;
  /**
   * Read the page before the oldest event held, the newest one if none is. Resolves to whether that
   * was read: nothing is asked while another page is on its way, and a failure is told to nobody else
   * unless it is the newest page's (`ChatSession.error`).
   */
  loadOlder: (key: string) => Promise<boolean>;
  /**
   * Fill what the transcript is missing: ask the device for everything after the
   * last contiguous event (`session.history` with `after_seq`, A9) and merge it
   * by block, whatever the cause — a live event that skipped a `seq`, or a
   * cursor the gateway could not serve from its buffer (`resync`), in which case
   * the rows on screen stay while the device is asked.
   */
  repair: (key: string) => Promise<void>;
  /**
   * Try again whatever failed: subscribe afresh, which reads the newest page if
   * none was read and repairs what is missing. A load or a repair already on
   * its way is left to finish, except a newest page beside a subscribe that
   * failed.
   */
  retry: (key: string) => void;
  expandBlock: (key: string, blockId: string) => Promise<void>;
  send: (
    key: string,
    input: {
      text: string;
      attachments?: readonly SentFile[];
      mode: SendMode;
      /** A43: the `ts` of the queue entry an edited message goes back in place of. */
      queueTs?: number;
    },
  ) => Promise<void>;
  /**
   * Send a message nobody confirmed again, under the same id. Whatever becomes
   * of that, only its arrival settles it: a refusal rejects, and leaves it to
   * be tried once more.
   */
  retrySend: (id: string) => Promise<void>;
  /** The person gives up a message nobody confirmed, so it goes, words and all. */
  dismissSend: (id: string) => void;
  /** A27: run one slash command now; the row appears under the request's own id. */
  runCommand: (key: string, name: string, argument?: string) => Promise<void>;
  stop: (key: string) => Promise<void>;
  approve: (key: string, requestId: string, optionId: string, message?: string) => Promise<void>;
  answer: (key: string, requestId: string, answers: QuestionAnswers) => Promise<void>;
  /** A43: take a message out of the line; it leaves Up next once the device has answered. */
  removeQueued: (key: string, queuedId: string) => Promise<void>;
  /** Sign-out: nothing of the previous account stays in the tab (`signOut`). */
  reset: () => void;
}

function patch(
  set: (fn: (s: ChatState) => Partial<ChatState>) => void,
  key: string,
  update: (chat: ChatSession) => ChatSession,
): void {
  set((s) => {
    const chat = s.sessions[key];
    if (!chat) return {};
    return { sessions: { ...s.sessions, [key]: update(chat) } };
  });
}

/** Apply live events to the session summary with a single store write. */
function upsertSessionFrom(key: string, events: readonly SessionEvent[]): void {
  const sessions = useSessions.getState();
  const session = sessions.sessions[key];
  if (!session) return;
  const next = foldSession(session, events);
  if (next !== session) sessions.upsert(next);
}

/** The session's summary counts what Up next lists, also where that changed without a snapshot. */
function countQueue(key: string, before: readonly QueuedMessage[] | undefined): void {
  const queue = useChat.getState().sessions[key]?.queue;
  const { sessions, upsert } = useSessions.getState();
  const session = sessions[key];
  if (!queue || queue === before || !session || session.queued === queue.length) return;
  upsert({ ...session, queued: queue.length });
}

export const useChat = create<ChatState>((set, get) => ({
  sessions: {},

  open: (deviceId, sessionId, options = {}) => {
    const sent = epoch;
    const key = sessionKey(deviceId, sessionId);
    const lastSeq = useSessions.getState().sessions[key]?.last_seq;
    if (!get().sessions[key]) {
      set((s) => ({ sessions: { ...s.sessions, [key]: blank(deviceId, sessionId) } }));
    } else {
      patch(set, key, (chat) => reopen(chat, options.fresh === true && isStale(chat, lastSeq)));
    }
    const socket = getSocket();
    const chat = get().sessions[key];
    if (!socket || !chat) return;
    // An unread newest page goes out beside the subscribe rather than
    // after its reply, and the two are merged by block whichever answers first.
    const both = chat.historyLoaded ? null : countAfterBoth(set, key);
    socket.subscribe(sessionId, chat.timeline.lastSeq || undefined, {
      onResult: (result) => {
        if (sent !== epoch) return;
        // Replayed state events can predate this summary after a device reconnect.
        // last_seq is an event cursor, not a version of the summary's state.
        useSessions.getState().upsert(result.session);
        patch(set, key, (c) => foldSubscribe(c, result));
        useOutbox.getState().forgetArrived(result.events, result.queue?.pending);
        both?.subscribed(result.session.last_seq);
        const next = get().sessions[key];
        if (next === undefined) return;
        const owed = owedAfterSubscribe(next, result.resync);
        if (owed === 'newest') void get().loadOlder(key);
        else if (owed === 'repair') void get().repair(key);
      },
      onError: (err) => {
        if (sent !== epoch || unconnected()) return;
        patch(set, key, (c) => ({
          ...c,
          subscription: 'failed',
          error: errorText(err, strings.errors.historyFailed),
        }));
      },
    });
    if (both === null) return;
    const generation = chat.generation;
    void get()
      .loadOlder(key)
      .then(() => {
        const read = get().sessions[key];
        if (sent === epoch && read?.historyLoaded && read.generation === generation) both.pageRead();
      });
  },

  close: (deviceId, sessionId) => {
    getSocket()?.unsubscribe(sessionId);
    const key = sessionKey(deviceId, sessionId);
    set((s) => {
      const chat = s.sessions[key];
      if (!chat) return {};
      closeTick += 1;
      return {
        sessions: evictClosed({
          ...s.sessions,
          [key]: { ...chat, closedSeq: closeTick, subscription: 'pending' },
        }),
      };
    });
  },

  reset: () => {
    epoch += 1;
    set({ sessions: {} });
  },

  ingestEvent: (sessionId, event, deviceId) => {
    const state = get();
    // `session_id` is globally unique (amendment A5); `device_id` only narrows
    // the lookup when the gateway supplied it.
    const entry = deviceId
      ? (state.sessions[sessionKey(deviceId, sessionId)] ??
        Object.values(state.sessions).find((c) => c.sessionId === sessionId))
      : Object.values(state.sessions).find((c) => c.sessionId === sessionId);
    if (!entry) return;
    useOutbox.getState().forgetArrived([event]);
    const key = entry.key;
    // At or below the cursor an event moves no cursor and leaves the session's
    // state alone. It can be a block the transcript is missing, which the reducer
    // merges, or a todos or queue snapshot newer than the one held.
    if (event.seq <= entry.timeline.lastSeq) {
      patch(set, key, (chat) => {
        const folded = foldLate(chat, event);
        const timeline = applyEvent(folded.timeline, event);
        return timeline === folded.timeline ? folded : adopt(folded, timeline);
      });
      return;
    }
    getSocket()?.updateCursor(sessionId, event.seq);
    patch(set, key, (chat) => {
      const folded = foldChat(chat, event);
      return adopt(folded, applyEvent(folded.timeline, event));
    });
    upsertSessionFrom(key, [event]);
    countQueue(key, entry.queue);
    // A skipped `seq` is asked for at once.
    repairIfOpen(get, key);
  },

  loadOlder: async (key) => {
    const chat = get().sessions[key];
    if (!chat || chat.historyLoading || !chat.historyHasMore) return false;
    const sent = epoch;
    // The rows this page is for: if they are started again before it answers,
    // it has nothing to join and is dropped.
    const generation = chat.generation;
    // Only the first page restores details, and only until a live event arrives.
    // History never changes the authoritative session summary.
    const isNewestPage = chat.timeline.oldestSeq === null;
    // Until the newest page has been read, a failure is the one the reader is
    // told about; an older page that fails is asked for again by scrolling up.
    const first = !chat.historyLoaded;
    const requestedSeq = chat.timeline.lastSeq;
    // What the device counted as its last event when the newest page was asked
    // for: the page holds everything stored up to it.
    const counted = isNewestPage ? (useSessions.getState().sessions[key]?.last_seq ?? 0) : 0;
    patch(set, key, (c) => ({ ...c, historyLoading: true, pagesAsked: c.pagesAsked + 1 }));
    try {
      const oldest = chat.timeline.oldestSeq;
      const result = await rpc('session.history', {
        ...historyPage(chat.sessionId),
        ...(oldest === null ? {} : { before_seq: oldest }),
      });
      if (sent !== epoch) return false;
      patch(set, key, (c) => {
        if (c.generation !== generation) return c;
        const folded = foldPage(c, result.events, isNewestPage && c.timeline.lastSeq === requestedSeq);
        return {
          ...folded,
          timeline: coverThrough(
            isNewestPage
              ? mergeNewestPage(folded.timeline, result.events)
              : mergeHistory(folded.timeline, result.events),
            counted,
          ),
          historyLoading: false,
          historyHasMore: result.has_more,
          historyLoaded: true,
          // Read beside the subscribe, the page clears no failure of it.
          error: first && c.subscription !== 'failed' ? null : c.error,
        };
      });
      useOutbox.getState().forgetArrived(result.events);
      // A hole noticed while the failure held the repair back is asked for now.
      repairIfOpen(get, key);
      return true;
    } catch (err) {
      if (sent !== epoch) return false;
      const told = first && !unconnected();
      patch(set, key, (c) =>
        c.generation !== generation
          ? c
          : {
              ...c,
              historyLoading: false,
              error: told ? errorText(err, strings.errors.historyFailed) : c.error,
            },
      );
      return false;
    }
  },

  repair: async (key) => {
    const chat = get().sessions[key];
    if (!chat || repairsInFlight.has(key)) return;
    const sent = epoch;
    const after = chat.timeline.contiguousSeq;
    // What the device counted as its last event when the repair began: once the
    // walk is complete, nothing is missing up to it.
    const counted = useSessions.getState().sessions[key]?.last_seq ?? 0;
    repairsInFlight.add(key);
    patch(set, key, (c) => ({ ...c, repairing: true, timeline: beginRepair(c.timeline) }));
    try {
      let cursor = after;
      for (let page = 0; page < REPAIR_PAGES; page += 1) {
        const requested = get().sessions[key]?.timeline.lastSeq ?? 0;
        const result = await rpc('session.history', {
          ...historyPage(chat.sessionId),
          after_seq: cursor,
        });
        if (sent !== epoch) return;
        // A live event that arrived while the page was on its way is newer than
        // anything the page says about the session's state.
        patch(set, key, (c) => absorbMissed(c, result.events, c.timeline.lastSeq === requested));
        useOutbox.getState().forgetArrived(result.events);
        const last = result.events.at(-1);
        if (!result.has_more || !last) {
          patch(set, key, (c) => ({
            ...c,
            timeline: coverThrough(c.timeline, counted),
            error: null,
          }));
          break;
        }
        cursor = last.seq;
        if (page === REPAIR_PAGES - 1) {
          // Too much to join: start the transcript again from the newest page.
          patch(set, key, restart);
          void get().loadOlder(key);
          return;
        }
      }
    } catch (err) {
      if (sent !== epoch) return;
      const told = !unconnected();
      patch(set, key, (c) => ({
        ...c,
        timeline: reopenGap(c.timeline, after),
        error: told ? errorText(err, strings.errors.historyFailed) : c.error,
      }));
      return;
    } finally {
      repairsInFlight.delete(key);
      patch(set, key, (c) => (c.repairing ? { ...c, repairing: false } : c));
    }
    // A skip noticed while the pages were on their way opened a new hole.
    repairIfOpen(get, key);
  },

  retry: (key) => {
    const chat = get().sessions[key];
    if (!chat || repairsInFlight.has(key)) return;
    // A page on its way is left to finish, unless the subscribe beside it
    // failed: the page cannot stand in for that, and opening again asks for
    // no second one while it is out.
    if (chat.historyLoading && chat.subscription !== 'failed') return;
    get().open(chat.deviceId, chat.sessionId);
  },

  expandBlock: async (key, blockId) => {
    const sent = epoch;
    const result = await rpc('session.block', { session_id: sessionIdOf(key), block_id: blockId });
    if (sent !== epoch) return;
    patch(set, key, (c) => ({ ...c, timeline: replaceBlock(c.timeline, result.event) }));
  },

  send: async (key, input) => {
    // A12: the request id is the block id the device will echo, so the message
    // can be rendered now and replaced in place when the device confirms it.
    const id = requestId();
    const attachments = input.attachments ?? [];
    const at = Date.now();
    showPending(set, key, { id, text: input.text, attachments, at });
    const message: PendingSend = {
      id,
      sessionKey: key,
      sessionId: sessionIdOf(key),
      text: input.text,
      attachments,
      mode: input.mode,
      ...(input.queueTs === undefined ? {} : { queueTs: input.queueTs }),
      at,
      error: null,
    };
    useOutbox.getState().add(message);
    const sentIn = epoch;
    const above = isForTheLine(message) ? filesAbove(message) : null;
    if (above) {
      useOutbox.getState().add({ ...message, behind: true });
      await above;
      if (sentIn !== epoch) return;
      // Its answer is waited for from now on.
      useOutbox.getState().add({ ...message, at: Date.now() });
    }
    try {
      await deliver(set, message);
    } catch (err) {
      // A sign-out ended its files on their way, and nobody is left to hand it back to.
      if (sentIn !== epoch) return;
      // It went nowhere, so its words go back to where they were written.
      withdraw(set, message);
      throw err;
    }
  },

  retrySend: async (id) => {
    const unconfirmed = useOutbox.getState().pending[id];
    if (!unconfirmed) return;
    // Nothing leaves without a connection, so nothing about the message changes.
    if (unconnected()) throw noConnection();
    const message = { ...unconfirmed, at: Date.now(), error: null };
    useOutbox.getState().add(message);
    // The row is normally still there; a retry after a resync has to re-add it.
    showPending(set, message.sessionKey, message);
    try {
      await deliver(set, message);
    } catch (err) {
      // Refused this time, it may still have arrived the time before.
      useOutbox.getState().fail(id, reasonOf(err));
      if (!(err instanceof NotBrought && err.cancelled)) throw err;
    }
  },

  dismissSend: (id) => {
    const message = useOutbox.getState().pending[id];
    if (!message) return;
    withdraw(set, message);
    letGo(deviceIdOf(message.sessionKey), message.attachments);
  },

  /**
   * A27: `session.command` echoes the command as a `user_message` under this
   * request's id, exactly as `session.send` echoes a message, so the row is
   * drawn now and replaced in place when the device confirms it. The result is
   * `{}` and the outcome arrives as events; it runs now or not at all, so there
   * is nothing to retry, and a refusal takes the row away and travels on to the
   * composer, which reports it under the field. The answer can take longer than
   * anybody waits for one, as a device from before A85 has it only once the agent
   * is through; by then its own row says that the command has arrived. One that
   * waits its turn goes by `send`, as the line it is (A85), and so does one that
   * was refused over a turn nobody here had heard of.
   */
  runCommand: async (key, name, argument) => {
    const id = requestId();
    const text = argument ? `/${name} ${argument}` : `/${name}`;
    showPending(set, key, { id, text, attachments: [], at: Date.now() });
    try {
      await rpc(
        'session.command',
        { session_id: sessionIdOf(key), name, ...(argument ? { argument } : {}) },
        { id },
      );
    } catch (err) {
      // With the device's own row there, only the answer is missing.
      if (unanswered(err) && get().sessions[key]?.timeline.items[id]) return;
      patch(set, key, (c) => ({ ...c, timeline: removeOptimistic(c.timeline, id) }));
      throw err;
    }
    // The device took it, so the row is no longer an uncertain delivery; it
    // stands until the echo arrives under the same id.
    patch(set, key, (c) => ({ ...c, timeline: markAccepted(c.timeline, id, 'sent') }));
  },

  stop: async (key) => {
    await rpc('session.stop', { session_id: sessionIdOf(key) });
  },

  approve: async (key, request_id, option_id, message) => {
    await rpc('session.approve', {
      session_id: sessionIdOf(key),
      request_id,
      option_id,
      ...(message ? { message } : {}),
    });
  },

  answer: async (key, request_id, answers) => {
    await rpc('session.answer', { session_id: sessionIdOf(key), request_id, answers });
  },

  removeQueued: (key, queuedId) => {
    const entry = `${key}/${queuedId}`;
    const asked = removalsInFlight.get(entry);
    if (asked) return asked;
    const removal = takeOut(set, key, queuedId).finally(() => removalsInFlight.delete(entry));
    removalsInFlight.set(entry, removal);
    return removal;
  },
}));

type Setter = (fn: (s: ChatState) => Partial<ChatState>) => void;

/**
 * The newest page and the subscribe went out together (`docs/WEB.md`
 * § "Opening a conversation"), the subscribe first, so the page holds at least
 * everything up to the count the subscribe's reply carries. Once both have
 * answered, whichever came first, nothing up to that count is missing
 * (`docs/DESIGN.md` § "Keeping a transcript whole": what the device never
 * stored is not a hole).
 */
function countAfterBoth(
  set: Setter,
  key: string,
): { subscribed: (count: number) => void; pageRead: () => void } {
  let counted: number | null = null;
  let read = false;
  const cover = () => {
    if (counted === null || !read) return;
    const seq = counted;
    patch(set, key, (chat) => ({ ...chat, timeline: coverThrough(chat.timeline, seq) }));
  };
  return {
    subscribed: (count) => {
      counted = count;
      cover();
    },
    pageRead: () => {
      read = true;
      cover();
    },
  };
}

/** Put a message in the timeline before the device has echoed it back. */
function showPending(
  set: Setter,
  key: string,
  input: { id: string; text: string; attachments: readonly SentFile[]; at: number },
): void {
  patch(set, key, (chat) => ({
    ...chat,
    timeline: addOptimistic(chat.timeline, {
      id: input.id,
      text: input.text,
      attachments: input.attachments.map(metadataOf),
      at: input.at,
    }),
  }));
}

/** A3: of a file inside a message the wire carries base64 and the device computes the size; so do we. */
function metadataOf(file: SentFile): Attachment {
  const size = isAtHand(file) ? file.size : base64Size(file.data_base64);
  return { name: file.name, mime: file.mime, size };
}

/** A file as the message names or carries it. */
function onTheWire(file: SentFile): OutgoingAttachment {
  const { name, mime } = file;
  return isAtHand(file)
    ? { name, mime, upload_id: file.upload_id }
    : { name, mime, data_base64: file.data_base64 };
}

/** Take a message back: there is nothing to retry, and its row goes. */
function withdraw(set: Setter, { id, sessionKey: key }: PendingSend): void {
  useOutbox.getState().clear(id);
  patch(set, key, (chat) => ({ ...chat, timeline: removeOptimistic(chat.timeline, id) }));
}

/**
 * Apply what the device answered to a `session.send` to the message's row.
 * `queued` moves it into the composer's Up next list, which stands for the
 * message until the device dequeues it and emits the `user_message` under the
 * same id (A43).
 *
 * `sent` and `steered` leave the row where it is and only note the answer. A
 * steered message reaches the agent at its next step, so the device emits its
 * block after whatever was already streaming (A14); the row waits there, for
 * however long that takes, and no longer counts as an uncertain delivery.
 */
function noteAnswer(set: Setter, message: PendingSend, { accepted }: SendResult): void {
  const { id, sessionKey: key } = message;
  const before = useChat.getState().sessions[key]?.queue;
  patch(set, key, (chat) =>
    accepted === 'queued'
      ? moveToQueue(chat, message)
      : { ...chat, timeline: markAccepted(chat.timeline, id, accepted) },
  );
  countQueue(key, before);
}

/** The answer alone takes the entry out: the gateway can hold the snapshot back (A56). */
async function takeOut(set: Setter, key: string, queued_id: string): Promise<void> {
  await rpc('session.queue_remove', { session_id: sessionIdOf(key), queued_id });
  // A12: the queue entry carries the request id, so a send left unconfirmed
  // must not go on offering a Retry for a message that is gone.
  useOutbox.getState().clear(queued_id);
  const before = useChat.getState().sessions[key]?.queue;
  patch(set, key, (chat) => dropFromQueue(chat, queued_id));
  countQueue(key, before);
}

/** Error codes that leave no doubt: the gateway rejected the message, or it never left. */
const DEFINITE_FAILURES = new Set([
  'bad_request',
  'unauthorized',
  'forbidden',
  'not_found',
  'conflict',
  'agent_unavailable',
  'unsupported',
  'too_large',
  'device_offline',
  'disconnected',
]);

const reasonOf = (err: unknown): string => (err instanceof Error ? err.message : 'send failed');

const post = (send: PendingSend): Promise<SendResult> =>
  rpc(
    'session.send',
    {
      session_id: send.sessionId,
      text: send.text,
      mode: send.mode,
      ...(send.attachments.length > 0 ? { attachments: send.attachments.map(onTheWire) } : {}),
      ...(send.queueTs === undefined ? {} : { queue_ts: send.queueTs }),
    },
    { id: send.id },
  );

/** What goes to the end of the queue: a slash command that waits its turn (A85). An edited entry has its place. */
const isForTheLine = ({ mode, queueTs }: PendingSend): boolean => mode === 'queue' && queueTs === undefined;

/**
 * A78: the messages above this one whose files are still on their way, or null where there is none. Resolves once
 * each of them has left, or has come back.
 */
function filesAbove({ id, sessionKey: key }: PendingSend): Promise<void> | null {
  const { forSession } = useOutbox.getState();
  const above = forSession(key).filter((send) => send.id !== id && waitsForFiles(send));
  if (above.length === 0) return null;
  return new Promise((resolve) => {
    const stop = useOutbox.subscribe(({ pending }) => {
      const waits = (at: string): boolean => pending[at] !== undefined && waitsForFiles(pending[at]);
      if (above.some((send) => waits(send.id))) return;
      stop();
      resolve();
    });
  });
}

/**
 * A78: the message goes once its files are on the computer. One that lost them
 * meanwhile, after a week or a reset, says `not_found`, as one without the
 * session does; they are brought again if any is missing, and the message goes
 * once more under the same id.
 */
async function postWithFiles(send: PendingSend): Promise<SendResult> {
  const files = send.attachments.filter(isAtHand);
  if (files.length === 0) return post(send);
  const bring = (): Promise<boolean> => bringFiles(send.id, deviceIdOf(send.sessionKey), files);
  if (!send.brought) {
    await bring();
    // Its answer is waited for from now on, and a Retry starts here.
    useOutbox.getState().add({ ...send, at: Date.now(), brought: true });
  }
  try {
    return await post(send);
  } catch (err) {
    const lost = err instanceof RequestError && err.code === 'not_found';
    if (!lost || !(await bring())) throw err;
    return post(send);
  }
}

/**
 * Send what the outbox holds under its own request id. A Retry sends the same
 * entry again, so everything the first attempt carried — the files, the mode,
 * and the A43 `queue_ts` that puts an edited message back in its place — goes
 * with it. A definite refusal is thrown, and what it means for the message is
 * for whoever sent it to say.
 */
async function deliver(set: Setter, send: PendingSend): Promise<void> {
  let result: SendResult;
  try {
    result = await postWithFiles(send);
  } catch (err) {
    const code = err instanceof RequestError ? err.code : 'internal';
    if (err instanceof NotBrought || DEFINITE_FAILURES.has(code)) throw err;
    // Uncertain delivery: never auto-resend, let the user retry with the same id.
    useOutbox.getState().fail(send.id, reasonOf(err));
    return;
  }
  noteAnswer(set, send, result);
  useOutbox.getState().clear(send.id);
}

