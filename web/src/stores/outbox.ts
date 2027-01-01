/**
 * Unconfirmed `session.send` requests. The contract forbids automatic resends,
 * so this only remembers enough for the user to press Retry with the same id.
 */
import { create } from 'zustand';
import { isAtHand, type FileAtHand } from '../features/chat/attachments';
import { RequestError } from '../lib/ws';
import type { CarriedAttachment, QueuedMessage, SessionEvent } from '../protocol/types';
import type { SendMode } from '../protocol/frames';

/** A file of a message: inside it, or on the computer already by the time the message gets there (A78). */
export type SentFile = CarriedAttachment | FileAtHand;

export interface PendingSend {
  id: string;
  sessionKey: string;
  sessionId: string;
  text: string;
  attachments: readonly SentFile[];
  /** A78: the files that travel ahead of it have all arrived, so it can go. */
  brought?: true;
  /** It is for the queue, and has not left: the files of a message above it are still on their way. */
  behind?: true;
  mode: SendMode;
  /** A43: where an edited queued message goes back into the line; a Retry keeps it. */
  queueTs?: number;
  /** When it was sent last: a Retry is waited for as long as a first send. */
  at: number;
  /** Set once nobody can say whether it arrived, which is what a Retry is offered for. */
  error: string | null;
}

/**
 * Whether a request got no answer, which leaves open what became of it: the time ran out, here or at the
 * gateway, or the connection went while it was out, which the socket reports without a word. Every other
 * failure is an answer, or a request that never left.
 */
export const unanswered = (err: unknown): boolean =>
  err instanceof RequestError &&
  (err.code === 'timeout' || (err.code === 'internal' && err.message === ''));

/** A78: whether a message has not left, as its own files are still on their way to the computer. */
export const waitsForFiles = ({ attachments, brought, error }: PendingSend): boolean =>
  !brought && error === null && attachments.some(isAtHand);

/** Whether one of this conversation does. */
export const hasFilesOnTheWay =
  (key: string) =>
  ({ pending }: Pick<OutboxState, 'pending'>): boolean =>
    Object.values(pending).some((send) => send.sessionKey === key && waitsForFiles(send));

interface OutboxState {
  pending: Record<string, PendingSend>;
  add: (send: PendingSend) => void;
  fail: (id: string, error: string) => void;
  clear: (id: string) => void;
  /**
   * What the device names it has, so nothing is left to retry, whatever became
   * of the answer to the send. Only the id shows that: the same words can have
   * come from somewhere else.
   */
  forgetArrived: (events: readonly SessionEvent[], queue?: readonly QueuedMessage[]) => void;
  forSession: (key: string) => PendingSend[];
  /** Sign-out: nothing of the previous account stays in the tab (`signOut`). */
  reset: () => void;
}

/** A12: a message is echoed, and held in the device's queue, under the id it was sent with. */
function named(event: SessionEvent): string[] {
  if (event.kind === 'user_message') return [event.block_id];
  return event.kind === 'queue' ? event.pending.map(({ id }) => id) : [];
}

export const useOutbox = create<OutboxState>((set, get) => ({
  pending: {},
  add: (send) => set((s) => ({ pending: { ...s.pending, [send.id]: send } })),
  fail: (id, error) =>
    set((s) => {
      const entry = s.pending[id];
      if (!entry) return s;
      return { pending: { ...s.pending, [id]: { ...entry, error } } };
    }),
  clear: (id) =>
    set((s) => {
      if (!s.pending[id]) return s;
      const next = { ...s.pending };
      delete next[id];
      return { pending: next };
    }),
  forgetArrived: (events, queue = []) => {
    for (const id of [...events.flatMap(named), ...queue.map((item) => item.id)]) get().clear(id);
  },
  forSession: (key) => Object.values(get().pending).filter((p) => p.sessionKey === key),
  reset: () => set({ pending: {} }),
}));
