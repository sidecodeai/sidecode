/**
 * The mock device's scripted remote turn, so what `npm run dev:mock` does can be
 * read without a socket: in any session, not only the demo's, the turn stops
 * at its approval and then at its question and goes on when each is answered;
 * each turn has ids of its own, so a second turn in a session neither reuses nor
 * reopens the first one's blocks or cards; only its end takes the next queued
 * message; and Stop, or a send that interrupts, takes back everything the
 * interrupted turn still had on its way, leaving other sessions' scripts alone.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { turnPlayer } from '../mock/turns';
import type { Step } from '../mock/script';
import type { SessionEvent } from '../src/protocol/types';

const blockOf = (event: SessionEvent) => ('block_id' in event ? event.block_id : undefined);
const requestOf = (event: SessionEvent) => ('request_id' in event ? event.request_id : undefined);
const turnOf = (event: SessionEvent) => ('turn_id' in event ? event.turn_id : undefined);

/** A player whose events are recorded per session. */
function recorded() {
  const events: { sessionId: string; event: SessionEvent }[] = [];
  const ended: string[] = [];
  const perform = (sessionId: string, step: Step) => {
    events.push({ sessionId, event: step.event(events.length + 1, Date.now()) });
  };
  const turns = turnPlayer(perform, (sessionId) => ended.push(sessionId));
  const of = (sessionId: string) => events.filter((e) => e.sessionId === sessionId).map((e) => e.event);
  const kinds = (sessionId: string) => of(sessionId).map((event) => event.kind);
  /** The last status a session's script reported. */
  const lastState = (sessionId: string) => {
    const status = of(sessionId).filter((event) => event.kind === 'status').at(-1);
    return status?.kind === 'status' ? status.state : undefined;
  };
  /** The request id of the latest card of `kind` the session showed. */
  const card = (sessionId: string, kind: 'approval' | 'question') => {
    const shown = of(sessionId).filter((event) => event.kind === kind).at(-1);
    return shown ? (requestOf(shown) ?? '') : '';
  };
  const approve = (sessionId: string) => turns.approved(sessionId, card(sessionId, 'approval'));
  const answer = (sessionId: string) => turns.answered(sessionId, card(sessionId, 'question'));
  return { events, ended, turns, of, kinds, lastState, card, approve, answer };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('a scripted remote turn', () => {
  it('stops at its approval, then its question, and ends only once both are answered', () => {
    const { ended, turns, lastState, kinds, approve, answer } = recorded();
    turns.startTurn('ses-new', 'Hello from QA', 'req-1');
    vi.runAllTimers();
    expect(lastState('ses-new')).toBe('needs_approval');
    expect(kinds('ses-new')).toContain('approval');
    expect(ended).toEqual([]);

    approve('ses-new');
    vi.runAllTimers();
    expect(lastState('ses-new')).toBe('needs_input');
    expect(kinds('ses-new')).toContain('question');
    expect(ended).toEqual([]);

    answer('ses-new');
    vi.runAllTimers();
    expect(lastState('ses-new')).toBe('idle');
    expect(kinds('ses-new').filter((kind) => kind === 'turn_completed')).toHaveLength(1);
    expect(ended).toEqual(['ses-new']);
  });

  it('goes on only from the card it waits at', () => {
    const { ended, turns, events, card } = recorded();
    turns.startTurn('ses-new', 'Hello from QA');
    turns.approved('ses-new', 'req-not-shown-yet');
    vi.runAllTimers();
    const approval = card('ses-new', 'approval');
    const shown = events.length;

    turns.answered('ses-new', approval);
    turns.approved('ses-new', 'req-some-other-card');
    vi.runAllTimers();
    expect(events).toHaveLength(shown);

    turns.approved('ses-new', approval);
    turns.approved('ses-new', approval);
    vi.runAllTimers();
    expect(events.filter(({ event }) => event.kind === 'question')).toHaveLength(1);
    expect(ended).toEqual([]);
  });

  it('plays every session of its own, the demo session and a new one alike', () => {
    const { ended, turns, lastState, approve, answer } = recorded();
    for (const sessionId of ['ses-flaky', 'ses-new']) turns.startTurn(sessionId, 'Go');
    vi.runAllTimers();
    for (const sessionId of ['ses-flaky', 'ses-new']) approve(sessionId);
    vi.runAllTimers();
    answer('ses-new');
    vi.runAllTimers();
    expect(lastState('ses-flaky')).toBe('needs_input');
    expect(lastState('ses-new')).toBe('idle');
    expect(ended).toEqual(['ses-new']);
  });
});

describe('two turns in a row in one session', () => {
  it('gives the second turn its own ids, so the first turn’s blocks and cards stay as they were', () => {
    const { ended, turns, of, lastState, card, approve, answer } = recorded();
    turns.startTurn('ses-new', 'Hello from QA', 'req-1');
    vi.runAllTimers();
    approve('ses-new');
    vi.runAllTimers();
    answer('ses-new');
    vi.runAllTimers();
    const first = of('ses-new');
    const firstApproval = card('ses-new', 'approval');
    const firstQuestion = card('ses-new', 'question');

    turns.startTurn('ses-new', 'Second from QA', 'req-2');
    vi.runAllTimers();
    const second = of('ses-new').slice(first.length);
    expect(second.find((event) => event.kind === 'user_message')).toMatchObject({ block_id: 'req-2' });

    const ids = (events: SessionEvent[], read: (event: SessionEvent) => string | undefined) =>
      new Set(events.map(read).filter((id): id is string => id !== undefined));
    for (const read of [blockOf, requestOf, turnOf]) {
      const earlier = ids(first, read);
      expect([...ids(second, read)].filter((id) => earlier.has(id))).toEqual([]);
    }
    expect(second.filter((event) => event.kind === 'assistant_text').length).toBeGreaterThan(0);
    expect(lastState('ses-new')).toBe('needs_approval');

    // The first turn's cards, already answered, move nothing.
    turns.approved('ses-new', firstApproval);
    turns.answered('ses-new', firstQuestion);
    vi.runAllTimers();
    expect(of('ses-new').slice(first.length)).toHaveLength(second.length);

    approve('ses-new');
    vi.runAllTimers();
    answer('ses-new');
    vi.runAllTimers();
    const startedIn = (events: SessionEvent[]) => turnOf(events.find((event) => event.kind === 'turn_started')!);
    const completed = of('ses-new').filter((event) => event.kind === 'turn_completed');
    expect(completed.map(turnOf)).toEqual([startedIn(first), startedIn(second)]);
    expect(lastState('ses-new')).toBe('idle');
    expect(ended).toEqual(['ses-new', 'ses-new']);
  });
});

describe('Stop', () => {
  it('takes back the rest of the interrupted turn, its approval included', () => {
    const { ended, turns, events, approve, answer } = recorded();
    turns.startTurn('ses-new', 'Hello from QA');
    vi.advanceTimersByTime(1_000);
    const shown = events.length;
    expect(shown).toBeGreaterThan(0);

    turns.cancel('ses-new');
    vi.runAllTimers();
    expect(events).toHaveLength(shown);
    expect(events.some(({ event }) => event.kind === 'approval')).toBe(false);

    approve('ses-new');
    answer('ses-new');
    vi.runAllTimers();
    expect(events).toHaveLength(shown);
    expect(ended).toEqual([]);
  });

  it('forgets where a turn waited, so a late answer plays nothing', () => {
    const { turns, events, approve } = recorded();
    turns.startTurn('ses-new', 'Hello from QA');
    vi.runAllTimers();
    turns.cancel('ses-new');
    const shown = events.length;
    approve('ses-new');
    vi.runAllTimers();
    expect(events).toHaveLength(shown);
  });

  it('leaves the other sessions’ scripts running', () => {
    const { turns, lastState } = recorded();
    turns.startTurn('ses-new', 'Hello from QA');
    turns.startTurn('ses-other', 'Hello too');
    vi.advanceTimersByTime(1_000);
    turns.cancel('ses-new');
    vi.runAllTimers();
    expect(lastState('ses-other')).toBe('needs_approval');
    expect(lastState('ses-new')).toBe('running');
  });

  it('clears the way for an interrupting send: only the new turn plays and goes on', () => {
    const { events, ended, turns, lastState, approve, answer } = recorded();
    turns.startTurn('ses-new', 'Hello from QA', 'req-1');
    vi.advanceTimersByTime(1_000);
    const before = events.length;

    // session.send with mode "interrupt": cancel, then the new turn.
    turns.cancel('ses-new');
    turns.startTurn('ses-new', 'Do this instead', 'req-2');
    vi.runAllTimers();
    const after = events.slice(before).map(({ event }) => event.kind);
    expect(after.filter((kind) => kind === 'turn_started')).toHaveLength(1);
    expect(after.filter((kind) => kind === 'user_message')).toHaveLength(1);
    expect(events.filter(({ event }) => event.kind === 'approval')).toHaveLength(1);
    expect(lastState('ses-new')).toBe('needs_approval');

    approve('ses-new');
    vi.runAllTimers();
    answer('ses-new');
    vi.runAllTimers();
    expect(events.filter(({ event }) => event.kind === 'turn_completed')).toHaveLength(1);
    expect(ended).toEqual(['ses-new']);
  });

  it('also takes back a step scheduled with later, such as the next queued message', () => {
    const { turns } = recorded();
    const run = vi.fn();
    turns.later('ses-new', 400, run);
    turns.cancel('ses-new');
    vi.runAllTimers();
    expect(run).not.toHaveBeenCalled();
  });
});
