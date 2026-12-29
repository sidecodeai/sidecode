/**
 * What a turn leaves open when it is stopped, closed the way a device closes
 * it: nobody can answer a card any more, so it expired; a call that was running
 * was cancelled; and a text ends where it had got to.
 */
import type { SessionEvent } from '../src/protocol/types';

/** The pieces of a text put together. */
const written = (pieces: readonly SessionEvent[]): string =>
  pieces.map((piece) => ('delta' in piece ? (piece.delta ?? '') : '')).join('');

/** How a block ends at `at`, or nothing for one that had ended by then. */
function ending(block: readonly SessionEvent[], at: number): SessionEvent[] {
  const last = block.at(-1);
  switch (last?.kind) {
    case 'approval':
    case 'question':
      return last.status === 'pending' ? [{ ...last, ts: at, status: 'expired' }] : [];
    case 'tool_call':
      return last.status === 'running'
        ? [{ ...last, ts: at, status: 'cancelled', ended_at: at, duration_ms: at - last.started_at }]
        : [];
    case 'thinking':
    case 'assistant_text': {
      if (last.done) return [];
      const { seq, kind, block_id } = last;
      return [{ seq, ts: at, kind, block_id, text: written(block), done: true }];
    }
    default:
      return [];
  }
}

/** Whether the last turn of a session has a card open, at which it waits for the person. */
export const waitsAtCard = (events: readonly SessionEvent[]): boolean =>
  leftOpen(events, 0).some(({ kind }) => kind === 'approval' || kind === 'question');

/** What closes the blocks that the last turn of a session has open at `at`, the oldest first. */
export function leftOpen(events: readonly SessionEvent[], at: number): SessionEvent[] {
  const blocks = new Map<string, SessionEvent[]>();
  const began = events.findLastIndex((event) => event.kind === 'turn_started');
  for (const event of events.slice(began + 1)) {
    if (!('block_id' in event) || event.block_id === undefined) continue;
    const block = blocks.get(event.block_id) ?? [];
    block.push(event);
    blocks.set(event.block_id, block);
  }
  return [...blocks.values()].flatMap((block) => ending(block, at));
}
