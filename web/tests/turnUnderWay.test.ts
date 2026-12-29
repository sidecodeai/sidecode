/** Which blocks the agent is at now: one a Stop cut short says that it runs for good. */
import { describe, expect, it } from 'vitest';
import { isUnderWay, turnSince, turnUnderWay } from '../src/features/chat/turnUnderWay';
import type { Session, SessionState } from '../src/protocol/types';
import type { TimelineItem, TimelineState } from '../src/stores/timeline';
import { asked, said, thought, timelineOf, tool } from './timelineItems';

const session = (state: SessionState, started?: number): Pick<Session, 'state' | 'turn'> => ({
  state,
  turn: started === undefined ? null : { turn_id: 't', started_at: started },
});

const underWay = (timeline: TimelineState, since: number | null): string[] => {
  const turn = turnUnderWay(timeline, since);
  return timeline.order.filter((key) => isUnderWay(timeline.items[key] as TimelineItem, turn));
};

describe('the turn under way', () => {
  it('begins when the device says it did', () => {
    expect(turnSince(session('running', 7000), true)).toBe(7000);
    expect(turnSince(session('needs_approval', 7000), true)).toBe(7000);
  });

  it('is there without a beginning for a terminal that is mirrored without its turns', () => {
    expect(turnSince(session('running'), true)).toBe(Number.POSITIVE_INFINITY);
    expect(turnSince(session('readonly'), true)).toBeNull();
  });

  it('is unknown for a session that rests, an unreachable device, and no session at all', () => {
    expect(turnSince(session('idle'), true)).toBeNull();
    expect(turnSince(session('running', 7000), false)).toBeNull();
    expect(turnSince(undefined, true)).toBeNull();
  });
});

describe('a block of the turn under way', () => {
  const running = { status: 'running' as const };

  it('is one without an end after the message that began the turn', () => {
    const timeline = timelineOf(asked('u1'), tool('t1', 'shell', 'ls'), tool('t2', 'shell', 'pytest', running), thought('th', { done: false }));
    expect(underWay(timeline, 1500)).toEqual(['t2', 'th']);
    expect(underWay(timeline, null)).toEqual([]);
  });

  it('is not one of an earlier turn, however that one ended', () => {
    const stopped = tool('old', 'shell', 'sleep 999', { ...running, started_at: 1500 });
    const ended = { kind: 'turn_completed', turn_id: 't', stop_reason: 'interrupted', duration_ms: 1 };
    expect(underWay(timelineOf(asked('u0'), stopped, ended), 9000)).toEqual([]);
    expect(underWay(timelineOf(asked('u0'), stopped, asked('u1')), 9000)).toEqual([]);
  });

  it('is still one with a message read in the middle of the turn behind it', () => {
    const timeline = timelineOf(
      asked('u1'),
      tool('t1', 'shell', 'pytest', { ...running, started_at: 2000 }),
      asked('steered', 'and lint it'),
    );
    expect(underWay(timeline, 1500)).toEqual(['t1']);
  });

  it('is one in a mirrored terminal, by its place alone', () => {
    const timeline = timelineOf(asked('u1'), said('a1', 'The', { done: false }));
    expect(underWay(timeline, Number.POSITIVE_INFINITY)).toEqual(['a1']);
  });
});
