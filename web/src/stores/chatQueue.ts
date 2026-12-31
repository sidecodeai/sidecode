/**
 * Up next between two of the device's `queue` snapshots. A message that waits stands in one place,
 * the conversation or Up next, whichever comes first: the answer to it, the snapshot that names it
 * or its own row; and one that is taken out leaves with the answer to that. None of this is a
 * snapshot: `queueSeq` stays, and the next one replaces it all (`docs/WEB.md` § "Up next and editing
 * a queued message (A43)"). Pure.
 */
import type { QueuedMessage, UserMessageEvent } from '../protocol/types';
import type { ChatSession } from './chat';
import type { PendingSend } from './outbox';
import { removeOptimistic } from './timeline';

/** The `ts` the device holds a message under, as far as this app can tell. */
function placeOf({ mode, queueTs, at }: PendingSend, queue: readonly QueuedMessage[]): number {
  if (queueTs !== undefined) return queueTs;
  const first = queue[0];
  const last = queue.at(-1);
  if (!first || !last) return at;
  return mode === 'interrupt' ? first.ts - 1 : Math.max(at, last.ts + 1);
}

/**
 * The device answered `queued`. The gateway lets that through while it holds the session's events
 * back (A56), so the message goes from its row into Up next at once, in front of the others when it
 * stops the turn. With no row left, a snapshot or the message itself came before the answer, and
 * knows better.
 */
export function moveToQueue(chat: ChatSession, message: PendingSend): ChatSession {
  const { id, text, attachments } = message;
  const timeline = removeOptimistic(chat.timeline, id);
  if (timeline === chat.timeline) return chat;
  const ts = placeOf(message, chat.queue);
  const files = attachments.length;
  const entry: QueuedMessage = { id, text, ts, ...(files > 0 ? { attachments: files } : {}) };
  const later = chat.queue.findIndex((item) => item.ts > ts);
  const place = later < 0 ? chat.queue.length : later;
  return {
    ...chat,
    timeline,
    queue: [...chat.queue.slice(0, place), entry, ...chat.queue.slice(place)],
  };
}

/** The message waits no longer, whether it was taken out or the agent has it. */
export function dropFromQueue(chat: ChatSession, queuedId: string): ChatSession {
  const queue = chat.queue.filter(({ id }) => id !== queuedId);
  return queue.length === chat.queue.length ? chat : { ...chat, queue };
}

/**
 * The agent has a message, so its entry goes: an attached session can draw one before the queue comes
 * without it (A19). Only what the agent does not have yet, a message that will be re-sent, stands in
 * both, its row and Up next.
 */
export function takeFromQueue(
  chat: ChatSession,
  { block_id, delivery }: UserMessageEvent,
): ChatSession {
  if (delivery !== undefined && delivery !== 'delivered') return chat;
  return dropFromQueue(chat, block_id);
}
