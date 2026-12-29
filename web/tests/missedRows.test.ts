/**
 * What the way back down counts: the rows that came since the reader left the
 * end of the transcript (`docs/DESIGN.md` § "Reading position").
 */
import { describe, expect, it } from 'vitest';
import { renderHook } from '@testing-library/react';
import { rowBuilder } from '../src/features/chat/timelineRows';
import { useMissedRows } from '../src/features/chat/useMissedRows';
import {
  addOptimistic,
  applyEvent,
  dropQueued,
  mergeHistory,
  removeOptimistic,
  type TimelineState,
} from '../src/stores/timeline';
import type { SessionEvent, TimelineDetail } from '../src/protocol/types';
import { asked, numbered, said, timelineOf, tool } from './timelineItems';

interface Drawn {
  timeline: TimelineState;
  /** When the turn under way began. None is known of while the computer is offline. */
  turnSince: number | null;
  detail: TimelineDetail;
  /** Whether the reader is at the end. */
  following: boolean;
}

/** A reader at the end of a transcript. Each call changes something and says what they missed. */
function readerOf(timeline: TimelineState, more: Partial<Drawn> = {}) {
  const build = rowBuilder();
  let drawn: Drawn = { timeline, turnSince: null, detail: 'simple', following: true, ...more };
  const { result, rerender } = renderHook(
    ({ detail, following, ...input }: Drawn) =>
      useMissedRows(build({ ...input, detail, kept: new Set() }), detail, following),
    { initialProps: drawn },
  );
  return (change: Partial<Drawn>): number => {
    drawn = { ...drawn, ...change };
    rerender(drawn);
    return result.current;
  };
}

/** The conversation with one more event, after all the others unless it says where. */
const and = (timeline: TimelineState, event: Record<string, unknown>, seq = timeline.lastSeq + 1): TimelineState =>
  applyEvent(timeline, { seq, ts: seq * 1000, ...event } as unknown as SessionEvent);

const AWAY = { following: false };
const RUNNING = { status: 'running' as const, started_at: 5000 };
const notice = (text: string): Record<string, unknown> => ({ kind: 'notice', level: 'info', text });

describe('the rows a reader missed', () => {
  it('are none at the end, and none as they leave it', () => {
    const start = timelineOf(said('a1'));
    const missed = readerOf(start);
    const longer = and(start, said('a2'));
    expect(missed({ timeline: longer })).toBe(0);
    expect(missed(AWAY)).toBe(0);
    expect(missed({ timeline: and(longer, said('a3')) })).toBe(1);

    expect(missed({ following: true })).toBe(0);
    expect(missed(AWAY)).toBe(0);
  });

  it('are counted once each, however much comes into one', () => {
    let timeline = timelineOf(said('a1'));
    const missed = readerOf(timeline);
    missed(AWAY);
    const comes = (event: Record<string, unknown>): number => {
      timeline = and(timeline, event);
      return missed({ timeline });
    };
    expect(comes(tool('r1', 'read', 'a.py'))).toBe(1);
    expect(comes(tool('r2', 'read', 'b.py'))).toBe(1);
    expect(comes(said('a2', 'The cause', { done: false }))).toBe(2);
    expect(comes({ kind: 'assistant_text', block_id: 'a2', delta: ' is found' })).toBe(2);
    expect(comes(notice('two'))).toBe(3);
  });

  it('are not one more for a step that joins the last row they had', () => {
    const start = timelineOf(tool('r1', 'read', 'a.py'));
    const missed = readerOf(start);
    missed(AWAY);
    const joined = and(start, tool('r2', 'read', 'b.py'));
    expect(missed({ timeline: joined })).toBe(0);
    expect(missed({ timeline: and(joined, said('a1')) })).toBe(1);
  });

  it('are told of what came late, behind something newer, and not of an older page', () => {
    const start = timelineOf(said('a1'));
    const missed = readerOf(start);
    missed(AWAY);
    const newer = and(start, notice('the newer one'), 3);
    expect(missed({ timeline: newer })).toBe(1);
    const late = and(newer, said('a2'), 2);
    expect(missed({ timeline: late })).toBe(2);
    const older = mergeHistory(late, numbered({ ...asked('u0'), seq: 0 }));
    expect(missed({ timeline: older })).toBe(2);
  });

  it('start again with another level of detail', () => {
    const start = timelineOf(said('a1'));
    const missed = readerOf(start, { turnSince: 1500 });
    missed(AWAY);
    const longer = and(start, said('a2'));
    expect(missed({ timeline: longer })).toBe(1);
    expect(missed({ detail: 'detailed' })).toBe(0);
    // There a step has its row from the start, and so it counts.
    expect(missed({ timeline: and(longer, tool('s1', 'shell', 'pytest', RUNNING)) })).toBe(1);
  });
});

/** At Simple a step that has not ended is told on the line under the rows, where that is known. */
describe('a step that has a row before it is done', () => {
  const start = timelineOf(asked('u1'), tool('r1', 'read', 'a.py'), tool('s1', 'shell', 'pytest', RUNNING));
  const atWork = { turnSince: 1500 };
  const offline = { turnSince: null };

  it('is not one the reader missed, whether its computer goes or comes back', () => {
    const missed = readerOf(start, atWork);
    missed(AWAY);
    expect(missed(offline)).toBe(0);
    expect(missed(atWork)).toBe(0);
    expect(missed({ timeline: and(start, tool('s1', 'shell', 'pytest')) })).toBe(1);
  });

  it('is one they had, if they left while it was there', () => {
    const missed = readerOf(start, offline);
    missed(AWAY);
    expect(missed(atWork)).toBe(0);
    expect(missed({ timeline: and(start, tool('s1', 'shell', 'pytest')) })).toBe(0);
  });

  it('counts for nothing when its turn is over without it, and the word of a stop does', () => {
    const missed = readerOf(start, atWork);
    missed(AWAY);
    expect(missed({ turnSince: null })).toBe(0);
    const over = { kind: 'turn_completed', turn_id: 't', duration_ms: 1 };
    expect(missed({ timeline: and(start, { ...over, stop_reason: 'completed' }) })).toBe(0);
    expect(missed({ timeline: and(start, { ...over, stop_reason: 'interrupted' }) })).toBe(1);
  });

  it('counts for nothing before its turn is known of either', () => {
    const missed = readerOf(timelineOf(asked('u1')));
    missed(AWAY);
    const begun = and(timelineOf(asked('u1')), tool('s1', 'shell', 'pytest', RUNNING));
    expect(missed({ timeline: begun })).toBe(0);
    expect(missed(atWork)).toBe(0);
    expect(missed({ timeline: and(begun, tool('s1', 'shell', 'pytest')) })).toBe(1);
  });

  it('is in one row with another begun with it, whichever ends first', () => {
    const missed = readerOf(timelineOf(asked('u1')), atWork);
    missed(AWAY);
    const both = and(and(timelineOf(asked('u1')), tool('r1', 'read', 'a.py', RUNNING)), tool('r2', 'read', 'b.py', RUNNING));
    expect(missed({ timeline: both })).toBe(0);
    const second = and(both, tool('r2', 'read', 'b.py'));
    expect(missed({ timeline: second })).toBe(1);
    expect(missed({ timeline: and(second, tool('r1', 'read', 'a.py')) })).toBe(1);
  });
});

describe('what the person sends while they are away', () => {
  const start = timelineOf(said('a1'));
  const sent = addOptimistic(start, { id: 'mine', text: 'And the README?', attachments: [], at: 1 });

  const away = () => {
    const missed = readerOf(start);
    missed(AWAY);
    return missed;
  };

  it('counts once, before the device has it and after', () => {
    const missed = away();
    expect(missed({ timeline: sent })).toBe(1);
    expect(missed({ timeline: and(sent, asked('mine', 'And the README?')) })).toBe(1);
  });

  it('counts for as long as it has a row: not in the queue, and not once it was refused', () => {
    const missed = away();
    expect(missed({ timeline: sent })).toBe(1);
    const queued = dropQueued(sent, ['mine']);
    expect(missed({ timeline: queued })).toBe(0);
    expect(missed({ timeline: and(queued, asked('mine', 'And the README?')) })).toBe(1);

    const another = away();
    another({ timeline: sent });
    expect(another({ timeline: removeOptimistic(sent, 'mine') })).toBe(0);
  });
});
