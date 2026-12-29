/**
 * A turn the usage limit ended, at Simple: which of the device's lines about it
 * share one row, whatever order they reach the app in. The sequences are the
 * devices' own, as `client/rc_client` sends them: what a turn failed with comes
 * last before its end, and a `resume` right after it.
 */
import { describe, expect, it } from 'vitest';
import { foldRows } from '../src/features/chat/foldRows';
import { rowBuilder, type Row, type Rows, type RowsInput } from '../src/features/chat/timelineRows';
import {
  applyEvent,
  applyEvents,
  emptyTimeline,
  mergeHistory,
  mergeMissed,
  mergeNewestPage,
  type TimelineItem,
  type TimelineState,
} from '../src/stores/timeline';
import type { SessionEvent } from '../src/protocol/types';
import { at, CLAUDE_WORDS, CODEX_WORDS, endedAtLimit, resume, scheduled, wentWrong } from './limitStops';
import { asked, numbered, said, thought, timelineOf, tool } from './timelineItems';

const input = (timeline: TimelineState, more: Partial<RowsInput> = {}): RowsInput => ({
  timeline,
  detail: 'simple',
  turnSince: null,
  kept: new Set(),
  ...more,
});

const build = (timeline: TimelineState, more: Partial<RowsInput> = {}): Rows => rowBuilder()(input(timeline, more));

const named = ({ key, event }: TimelineItem): string => {
  if (event.kind === 'error') return event.message;
  if (event.kind === 'turn_completed') return event.limit ? 'limit' : event.stop_reason;
  return event.kind === 'resume' ? event.status : key;
};

/** The rows by what is in them; the lines that share the one about a limit are in brackets. */
const drawn = (rows: readonly Row[]): (string | string[])[] =>
  rows.map((row) => {
    if (row.kind === 'limit') return [...row.errors, row.end, ...row.resumes].map(named);
    return row.kind === 'item' ? named(row.item) : row.steps.map(({ item }) => item.key).join('+');
  });

const rowsOf = (...events: Record<string, unknown>[]): (string | string[])[] => drawn(build(timelineOf(...events)).rows);

describe('a turn the usage limit ended', () => {
  it.each<[string, Record<string, unknown>[], (string | string[])[]]>([
    [
      'Claude Code in a terminal',
      [asked('u1'), wentWrong(CLAUDE_WORDS), endedAtLimit(), scheduled()],
      ['u1', [CLAUDE_WORDS, 'limit', 'scheduled']],
    ],
    [
      'Claude Code run by the device, which says it in its reply as well',
      [asked('u1'), said('a1', CLAUDE_WORDS), wentWrong(CLAUDE_WORDS), endedAtLimit(), scheduled()],
      ['u1', 'a1', [CLAUDE_WORDS, 'limit', 'scheduled']],
    ],
    [
      'Codex, whose own notification comes before the error of the turn and names nothing',
      [asked('u1'), wentWrong('codex error'), wentWrong(CODEX_WORDS), endedAtLimit(), scheduled()],
      ['u1', 'codex error', [CODEX_WORDS, 'limit', 'scheduled']],
    ],
    [
      'Antigravity, which says it in its reply and fails with nothing',
      [asked('u1'), said('a1', 'Individual quota reached.'), endedAtLimit(), scheduled()],
      ['u1', 'a1', ['limit', 'scheduled']],
    ],
    [
      'a session that does not go on by itself',
      [asked('u1'), wentWrong(CLAUDE_WORDS), endedAtLimit()],
      ['u1', [CLAUDE_WORDS, 'limit']],
    ],
    ['nothing but the end', [asked('u1'), endedAtLimit({ resets_at: null })], ['u1', ['limit']]],
  ])('is one row: %s', (_, events, rows) => {
    expect(rowsOf(...events)).toEqual(rows);
  });

  it('takes an error said twice in the same words, and one whose code is the limit', () => {
    expect(rowsOf(wentWrong(CODEX_WORDS), wentWrong(CODEX_WORDS), endedAtLimit())).toEqual([
      [CODEX_WORDS, CODEX_WORDS, 'limit'],
    ]);
    const coded = wentWrong('429', { code: 'rate_limit' });
    expect(rowsOf(coded, wentWrong(CODEX_WORDS), endedAtLimit())).toEqual([['429', CODEX_WORDS, 'limit']]);
  });

  it.each<[string, Record<string, unknown>[], (string | string[])[]]>([
    [
      'its code says it is about something else',
      [wentWrong('the connection was lost', { code: 'internal' }), endedAtLimit()],
      ['the connection was lost', ['limit']],
    ],
    [
      'it is not the last thing before the end',
      [wentWrong(CODEX_WORDS), asked('unread', 'and the docs', { source: 'queue' }), endedAtLimit()],
      [CODEX_WORDS, 'unread', ['limit']],
    ],
    [
      'the turn did not end at the limit',
      [wentWrong('boom'), { kind: 'turn_completed', turn_id: 't', stop_reason: 'error', duration_ms: 1 }],
      ['boom', 'error'],
    ],
  ])('leaves an error a row of its own when %s', (_, events, rows) => {
    expect(rowsOf(...events)).toEqual(rows);
  });

  it('takes in every time the device set right after it, and none it gave up', () => {
    const moved = resume('rescheduled', { at: at(16, 20) });
    expect(rowsOf(endedAtLimit(), scheduled(), moved, resume('cancelled', { reason: 'you sent a message' }))).toEqual([
      ['limit', 'scheduled', 'rescheduled'],
      'cancelled',
    ]);
    // The third stop in a row: the device tries no further.
    expect(rowsOf(wentWrong(CLAUDE_WORDS), endedAtLimit(), resume('dropped', { reason: 'the usage limit was reached three times' }))).toEqual([
      [CLAUDE_WORDS, 'limit'],
      'dropped',
    ]);
    // The device tried, was refused, and set another time: `fired` is no row, so nothing lies between.
    expect(rowsOf(endedAtLimit(), scheduled(), resume('fired'), moved)).toEqual([['limit', 'scheduled', 'rescheduled']]);
  });

  it('leaves a time that was set without it, or after something else, a row of its own', () => {
    expect(rowsOf(asked('u1'), scheduled())).toEqual(['u1', 'scheduled']);
    expect(rowsOf(endedAtLimit(), resume('cancelled'), scheduled())).toEqual([['limit'], 'cancelled', 'scheduled']);
  });

  it('is told anew each time the limit is hit', () => {
    const again = resume('rescheduled', { at: at(20, 50), attempts: 1 });
    expect(
      rowsOf(wentWrong(CLAUDE_WORDS), endedAtLimit(), scheduled(), asked('go on', '', { source: 'resume' }), wentWrong(CLAUDE_WORDS), endedAtLimit(), again),
    ).toEqual([[CLAUDE_WORDS, 'limit', 'scheduled'], 'go on', [CLAUDE_WORDS, 'limit', 'rescheduled']]);
  });

  it('is the lines it was at Detailed', () => {
    const timeline = timelineOf(wentWrong(CLAUDE_WORDS), endedAtLimit(), scheduled());
    expect(drawn(build(timeline, { detail: 'detailed' }).rows)).toEqual([CLAUDE_WORDS, 'limit', 'scheduled']);
  });
});

describe('the lines about a limit, however they come in', () => {
  const events = numbered(
    asked('u1'),
    thought('th1'),
    wentWrong(CODEX_WORDS),
    wentWrong(CODEX_WORDS),
    endedAtLimit(),
    scheduled(),
    resume('rescheduled', { at: at(16, 20) }),
    asked('u2'),
  );
  const whole = ['u1', 'th1', [CODEX_WORDS, CODEX_WORDS, 'limit', 'scheduled', 'rescheduled'], 'u2'];

  it('share their row whichever two pages of history they are cut into', () => {
    for (let cut = 1; cut < events.length; cut += 1) {
      const rows = rowBuilder();
      const newest = mergeNewestPage(emptyTimeline(), events.slice(cut));
      rows(input(newest));
      const all = rows(input(mergeHistory(newest, events.slice(0, cut))));
      expect(drawn(all.rows)).toEqual(whole);
    }
  });

  it('share it when a repair brings the end of the turn last', () => {
    const rows = rowBuilder();
    const end = events.findIndex(({ kind }) => kind === 'turn_completed');
    const missed = applyEvents(emptyTimeline(), events.filter((_, index) => index !== end));
    expect(drawn(rows(input(missed)).rows)).toEqual(['u1', 'th1', CODEX_WORDS, CODEX_WORDS, 'scheduled', 'rescheduled', 'u2']);
    expect(drawn(rows(input(mergeMissed(missed, [events[end] as SessionEvent]))).rows)).toEqual(whole);
  });

  it('are one thing that is new, with one key from the first line on', () => {
    const rows = rowBuilder();
    let timeline = timelineOf(asked('u1'));
    const keys = events.slice(3, 7).map((event) => {
      timeline = applyEvent(timeline, event);
      return rows(input(timeline)).rows.at(-1)?.key;
    });
    expect(keys).toEqual(Array(4).fill('error#4'));
  });

  it('lead to their row, and leave it the same object while nothing in it changes', () => {
    const rows = rowBuilder();
    const before = rows(input(applyEvents(emptyTimeline(), events)));
    const row = before.rows[2];
    expect(row?.kind).toBe('limit');
    expect(events.slice(2, 7).map(({ kind, seq }) => before.places.get(`${kind}#${seq}`))).toEqual([2, 2, 2, 2, 2]);

    const after = rows(input(applyEvent(before.input.timeline, { seq: 50, ts: 50_000, ...said('a1') } as unknown as SessionEvent)));
    expect(after.rows[2]).toBe(row);
  });

  it('leave the steps before them folded as they were', () => {
    const steps = Array.from({ length: 9 }, (_, i) => tool(`s${i}`, i % 2 === 0 ? 'shell' : 'read', `x${i}`));
    const none: ReadonlySet<string> = new Set();
    const folded = (...more: Record<string, unknown>[]) =>
      foldRows(build(timelineOf(...steps, ...more)).rows, { atLatest: true, cuts: none, opened: none, whole: none }).rows;
    const stop = [wentWrong(CLAUDE_WORDS), endedAtLimit(), scheduled()];
    expect(folded()).toHaveLength(6);
    expect(folded(...stop).slice(0, -1)).toEqual(folded());
    expect(folded(...stop).at(-1)?.kind).toBe('limit');
  });
});
