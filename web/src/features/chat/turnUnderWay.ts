/**
 * Which of a conversation's blocks the agent is at now. A block says that it
 * has not ended, but one that a Stop or a lost connection cut short goes on
 * saying so for good: only a block of the turn under way is being worked on.
 */
import type { Session, SessionEvent, SessionState } from '../../protocol/types';
import type { TimelineItem, TimelineState } from '../../stores/timeline';

export interface TurnUnderWay {
  /** When it began, by the device's clock; Infinity where the device does not say. */
  readonly since: number;
  /** The place of the last thing that began or ended a turn, so what follows it is of this one. */
  readonly after: number;
}

/** The person's answer is part of the turn that waits for it. */
const AT_WORK: ReadonlySet<SessionState> = new Set(['running', 'needs_approval', 'needs_input']);

/**
 * When the turn under way began, Infinity where the device does not say, or null
 * while none is. Of an unreachable device nothing is known to be under way.
 */
export function turnSince(session: Pick<Session, 'state' | 'turn'> | undefined, online: boolean): number | null {
  if (!session || !online) return null;
  if (session.turn) return session.turn.started_at;
  // A session in a terminal of its own is mirrored without its turns.
  return AT_WORK.has(session.state) ? Number.POSITIVE_INFINITY : null;
}

export function turnUnderWay(timeline: TimelineState, since: number | null): TurnUnderWay | null {
  if (since === null) return null;
  for (let i = timeline.order.length - 1; i >= 0; i -= 1) {
    const item = timeline.items[timeline.order[i] as string];
    if (item && isTurnEdge(item)) return { since, after: item.seq };
  }
  return { since, after: 0 };
}

/** A message that was read in the middle of a turn looks like one that began a turn. */
const isTurnEdge = ({ event, parentBlockId }: TimelineItem): boolean =>
  parentBlockId === null && (event.kind === 'user_message' || event.kind === 'turn_completed');

/** Whether the device has not said that the block ended. */
export function isUnfinished(event: SessionEvent): boolean {
  if (event.kind === 'tool_call') return event.status === 'running';
  return (event.kind === 'thinking' || event.kind === 'assistant_text') && !event.done;
}

/**
 * Whether the agent is at this block now. It is one of the turn's own when
 * nothing that begins or ends a turn came after it, or, with a message read in
 * the middle of the turn behind it, when it began after the turn did.
 */
export function isUnderWay(item: TimelineItem, turn: TurnUnderWay | null): boolean {
  if (turn === null || !isUnfinished(item.event)) return false;
  return item.seq > turn.after || beganAt(item) >= turn.since;
}

/** When the block began, by the device's clock, as nearly as this app can tell. */
export const beganAt = ({ event, began, ts }: TimelineItem): number =>
  event.kind === 'tool_call' ? event.started_at : (began ?? ts);
