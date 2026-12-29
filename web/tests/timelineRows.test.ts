/**
 * The rows of the transcript: which steps share one, what parts them, and that
 * an update redraws its own row only. `docs/DESIGN.md` § "The timeline".
 */
import { describe, expect, it } from 'vitest';
import { rowBuilder, type Block, type Row, type Rows, type RowsInput } from '../src/features/chat/timelineRows';
import { addOptimistic, applyEvent, applyEvents, emptyTimeline, mergeHistory, type TimelineState } from '../src/stores/timeline';
import type { SessionEvent, TimelineDetail } from '../src/protocol/types';
import { endedAtLimit, resume, scheduled, wentWrong } from './limitStops';
import { asked, numbered, said, thought, timelineOf, tool } from './timelineItems';

const NONE: ReadonlySet<string> = new Set();

const input = (timeline: TimelineState, more: Partial<RowsInput> = {}): RowsInput => ({
  timeline,
  detail: 'simple',
  turnSince: null,
  kept: NONE,
  ...more,
});

const build = (timeline: TimelineState, more: Partial<RowsInput> = {}): Rows => rowBuilder()(input(timeline, more));

const blockText = ({ item, inside }: Block): string =>
  inside.length === 0 ? item.key : `${item.key}(${inside.map(blockText).join(' ')})`;

/** A row as one word: a lone block by its key, steps as "read[r1 r2]". */
const drawn = ({ rows }: Pick<Rows, 'rows'>): string[] =>
  rows.map((row: Row) => (row.kind === 'steps' ? `${row.group}[${row.steps.map(blockText).join(' ')}]` : row.key));

describe('steps that share a row at Simple', () => {
  it('joins neighbours of one kind and parts those of another', () => {
    const timeline = timelineOf(
      asked('u1'),
      thought('th1'),
      thought('th2'),
      tool('r1', 'read', 'a.py'),
      tool('r2', 'read', 'b.py'),
      tool('r3', 'read', 'c.py'),
      tool('s1', 'shell', 'pytest'),
      tool('r4', 'read', 'd.py'),
      said('a1'),
    );
    expect(drawn(build(timeline))).toEqual([
      'u1',
      'think[th1 th2]',
      'read[r1 r2 r3]',
      'shell[s1]',
      'read[r4]',
      'a1',
    ]);
  });

  it('counts writing a file as changing it', () => {
    const timeline = timelineOf(tool('e1', 'edit', 'a.py'), tool('w1', 'write', 'b.py'), tool('e2', 'edit', 'c.py'));
    expect(drawn(build(timeline))).toEqual(['change[e1 w1 e2]']);
  });

  it('has every kind of the protocol, and calls the ones it does not know tools', () => {
    const kinds = ['shell', 'read', 'edit', 'search', 'web', 'subagent', 'todo', 'mcp', 'other', 'hologram'];
    const timeline = timelineOf(...kinds.map((kind) => tool(kind, kind, 'x')));
    expect(drawn(build(timeline))).toEqual([
      'shell[shell]',
      'read[read]',
      'change[edit]',
      'search[search]',
      'web[web]',
      'subagent[subagent]',
      'todo[todo]',
      'tool[mcp other hologram]',
    ]);
  });

  it('is parted by anything that is drawn between two steps', () => {
    const between: Record<string, unknown>[] = [
      said('x'),
      asked('x'),
      { kind: 'notice', block_id: 'x', level: 'info', text: 'reconnected' },
      { kind: 'error', block_id: 'x', message: 'boom' },
      { kind: 'approval', block_id: 'x', request_id: 'q', tool: 'Bash', title: 'ls', status: 'pending', options: [] },
      { kind: 'question', block_id: 'x', request_id: 'q', status: 'pending', questions: [] },
      // A27: what the person asked for with a slash command is no step of the agent's.
      { ...tool('x', 'other', '/usage'), tool: '/usage' },
    ];
    for (const event of between) {
      const timeline = timelineOf(tool('r1', 'read', 'a.py'), event, tool('r2', 'read', 'b.py'));
      expect(drawn(build(timeline))).toEqual(['read[r1]', 'x', 'read[r2]']);
    }
  });

  it('is not parted by what Simple leaves out, nor by a reply without a word yet', () => {
    const between = [asked('x', 'reporting back', { source: 'agent' }), said('x', '', { done: false })];
    for (const event of between) {
      const timeline = timelineOf(tool('r1', 'read', 'a.py'), event, tool('r2', 'read', 'b.py'));
      expect(drawn(build(timeline))).toEqual(['read[r1 r2]']);
    }
  });

  it('keeps what a sub-agent did inside its step, and brings what waits for the person out', () => {
    const timeline = timelineOf(
      tool('task', 'subagent', 'Audit clocks'),
      { ...tool('in1', 'read', 'clock.py'), parent_block_id: 'task' },
      { ...tool('deeper', 'subagent', 'Look closer'), parent_block_id: 'task' },
      { ...tool('in2', 'shell', 'ls'), parent_block_id: 'deeper' },
      { ...said('in3'), parent_block_id: 'task' },
      { kind: 'approval', block_id: 'ap', parent_block_id: 'task', request_id: 'q', tool: 'Bash', title: 'rm', status: 'pending', options: [] },
      tool('task2', 'subagent', 'Fix them'),
    );
    expect(drawn(build(timeline))).toEqual(['subagent[task(in1 deeper(in2) in3)]', 'ap', 'subagent[task2]']);
    expect(drawn(build(timeline, { detail: 'detailed' }))).toEqual([
      'subagent[task(in1 deeper(in2) in3 ap)]',
      'subagent[task2]',
    ]);
  });

  it('takes the key of its first step, and keeps it while others join', () => {
    let timeline = timelineOf(tool('r1', 'read', 'a.py'));
    const rows = rowBuilder();
    expect(rows(input(timeline)).rows[0]?.key).toBe('r1');
    timeline = applyEvents(timeline, [{ seq: 2, ts: 2000, ...tool('r2', 'read', 'b.py') } as unknown as SessionEvent]);
    expect(rows(input(timeline)).rows.map((row) => row.key)).toEqual(['r1']);
  });

  it('puts a send that is not confirmed yet at the end', () => {
    const timeline = addOptimistic(timelineOf(tool('r1', 'read', 'a.py')), { id: 'req', text: 'hi', attachments: [], at: 5 });
    expect(drawn(build(timeline))).toEqual(['read[r1]', 'req']);
  });
});

describe('the step under way', () => {
  const running = { status: 'running' as const, started_at: 5000 };
  const at = { turnSince: 1500 };

  it('has no row at Simple until it is done, and then joins the one before it', () => {
    const before = [asked('u1'), tool('r1', 'read', 'a.py')];
    expect(drawn(build(timelineOf(...before, tool('r2', 'read', 'b.py', running)), at))).toEqual(['u1', 'read[r1]']);
    expect(drawn(build(timelineOf(...before, tool('r2', 'read', 'b.py')), at))).toEqual(['u1', 'read[r1 r2]']);
  });

  it('is thinking and writing as well as a tool, but the words of a reply are drawn', () => {
    const timeline = timelineOf(asked('u1'), thought('th1', { done: false }));
    expect(drawn(build(timeline, at))).toEqual(['u1']);
    const writing = timelineOf(asked('u1'), said('a1', 'The cause', { done: false }));
    expect(drawn(build(writing, at))).toEqual(['u1', 'a1']);
  });

  it('parts the steps around it already, so that no row is torn in two when it is done', () => {
    // Two calls at once: the shell is still at it when the second read is done.
    const calls = (shell: object) => [
      asked('u1'),
      tool('r1', 'read', 'a.py'),
      tool('s1', 'shell', 'pytest', shell),
      tool('r2', 'read', 'b.py'),
    ];
    expect(drawn(build(timelineOf(...calls(running)), at))).toEqual(['u1', 'read[r1]', 'read[r2]']);
    expect(drawn(build(timelineOf(...calls({})), at))).toEqual(['u1', 'read[r1]', 'shell[s1]', 'read[r2]']);
  });

  it('stays where it is once the reader opened it', () => {
    const timeline = timelineOf(asked('u1'), tool('s1', 'shell', 'pytest', running));
    expect(drawn(build(timeline, { ...at, kept: new Set(['s1']) }))).toEqual(['u1', 'shell[s1]']);
  });

  it('has a row at Detailed from the start', () => {
    const timeline = timelineOf(asked('u1'), tool('s1', 'shell', 'pytest', running));
    expect(drawn(build(timeline, { ...at, detail: 'detailed' }))).toEqual(['u1', 'shell[s1]']);
  });

  it('is not a step that a Stop left without an end', () => {
    const timeline = timelineOf(
      asked('u0'),
      tool('s1', 'shell', 'sleep 999', { status: 'running', started_at: 1200 }),
      { kind: 'turn_completed', turn_id: 't', stop_reason: 'interrupted', duration_ms: 1 },
    );
    // Nothing is under way, and neither is it once the next turn is.
    expect(drawn(build(timeline))).toContain('shell[s1]');
    expect(drawn(build(timeline, { turnSince: 3000 }))).toContain('shell[s1]');
  });
});

describe('Detailed', () => {
  it('draws every step in a row of its own, and what agents say to each other', () => {
    const timeline = timelineOf(
      thought('th1'),
      thought('th2'),
      tool('r1', 'read', 'a.py'),
      asked('ag', 'reporting back', { source: 'agent' }),
      tool('r2', 'read', 'b.py'),
    );
    expect(drawn(build(timeline, { detail: 'detailed' }))).toEqual([
      'think[th1]',
      'think[th2]',
      'read[r1]',
      'ag',
      'read[r2]',
    ]);
  });
});

describe('an update', () => {
  const talk = () =>
    timelineOf(
      asked('u1'),
      tool('r1', 'read', 'a.py'),
      tool('r2', 'read', 'b.py'),
      tool('task', 'subagent', 'Audit'),
      { ...tool('in1', 'shell', 'ls', { status: 'running' }), parent_block_id: 'task' },
      said('a1', 'The cause', { done: false }),
    );
  const next = (event: Record<string, unknown>): SessionEvent => ({ seq: 50, ts: 50_000, ...event }) as unknown as SessionEvent;

  it('makes the row of its own block anew and leaves the others as they were', () => {
    const rows = rowBuilder();
    const timeline = talk();
    const before = rows(input(timeline));
    const after = rows(input(applyEvent(timeline, next({ kind: 'assistant_text', block_id: 'a1', delta: ' is found' }))));
    expect(after.places).toBe(before.places);
    expect(after.rows.map((row, index) => row === before.rows[index])).toEqual([true, true, true, false]);
  });

  it('reaches a step inside a sub-agent, and only its row', () => {
    const rows = rowBuilder();
    const timeline = talk();
    const before = rows(input(timeline));
    const grown = applyEvent(timeline, next({ ...tool('in1', 'shell', 'ls', { status: 'running', output: 'a.py' }), parent_block_id: 'task' }));
    const after = rows(input(grown));
    expect(after.rows.map((row, index) => row === before.rows[index])).toEqual([true, true, false, true]);
    const task = after.rows[2];
    expect(task?.kind === 'steps' ? task.steps[0]?.inside[0]?.item : null).toBe(grown.items.in1);
  });

  it('keeps the rows that did not change when a block comes or an older page does', () => {
    const rows = rowBuilder();
    const timeline = talk();
    const before = rows(input(timeline));
    const longer = applyEvent(timeline, next(said('a2')));
    const withNew = rows(input(longer));
    expect(withNew.rows.slice(0, 4)).toEqual(before.rows);
    withNew.rows.slice(0, 4).forEach((row, index) => expect(row).toBe(before.rows[index]));

    const older = mergeHistory(longer, [{ seq: 0, ts: 1, ...asked('u0') } as unknown as SessionEvent]);
    const withOlder = rows(input(older));
    withOlder.rows.slice(1).forEach((row, index) => expect(row).toBe(withNew.rows[index]));
  });
});

/** What a builder remembers only saves work: any history gives the rows a new one gives. */
describe('the same rows, however they came about', () => {
  /** A small generator of its own, so that a failure is the same on every run. */
  function dice(seed: number): (sides: number) => number {
    let state = seed;
    return (sides) => {
      state = (state * 1_103_515_245 + 12_345) % 2_147_483_648;
      return Math.floor((state / 2_147_483_648) * sides);
    };
  }

  const KINDS = ['shell', 'read', 'edit', 'write', 'search', 'mcp', 'subagent'];

  function someEvent(roll: (sides: number) => number, seq: number, ids: string[]): SessionEvent {
    const known = ids.length > 0 && roll(3) > 0;
    const id = known ? (ids[roll(ids.length)] as string) : `b${seq}`;
    if (!known) ids.push(id);
    const parent = ids.length > 3 && roll(6) === 0 ? ids[roll(ids.length)] : undefined;
    const base = { seq, ts: seq * 1000, parent_block_id: parent === id ? undefined : parent };
    const status = (['running', 'succeeded', 'failed'] as const)[roll(3)] ?? 'running';
    const choices = [
      { ...said(id), text: undefined, delta: roll(4) === 0 ? '' : 'word ', done: roll(2) === 0 },
      thought(id, { done: roll(2) === 0 }),
      tool(id, KINDS[roll(KINDS.length)] as string, `x${roll(4)}`, { status, started_at: seq * 1000 }),
      tool(id, KINDS[roll(KINDS.length)] as string, `x${roll(4)}`, { status, started_at: seq * 1000 }),
      asked(id, 'hello', { source: roll(3) === 0 ? 'agent' : 'remote' }),
      // What is said of a stop at the usage limit, whole or in part, often one right after the other.
      wentWrong(roll(2) === 0 ? 'out of quota' : 'boom', { code: roll(4) === 0 ? 'internal' : undefined }),
      endedAtLimit(),
      roll(3) === 0 ? resume('cancelled') : scheduled(),
    ];
    return { ...choices[roll(choices.length)], ...base } as unknown as SessionEvent;
  }

  it('holds over thousands of random updates', () => {
    for (let seed = 1; seed <= 12; seed += 1) {
      const roll = dice(seed);
      const rows = rowBuilder();
      const ids: string[] = [];
      let timeline = emptyTimeline();
      let detail: TimelineDetail = 'simple';
      let turnSince: number | null = null;
      let kept = NONE;
      for (let seq = 1; seq <= 250; seq += 1) {
        timeline = applyEvent(timeline, someEvent(roll, seq, ids));
        if (roll(40) === 0) detail = detail === 'simple' ? 'detailed' : 'simple';
        if (roll(15) === 0) turnSince = turnSince === null ? seq * 1000 : null;
        if (roll(20) === 0) kept = new Set([...kept, ids[roll(ids.length)] as string]);
        const now = input(timeline, { detail, turnSince, kept });
        const after = rows(now);
        const fresh = rowBuilder()(now);
        expect(after.rows).toEqual(fresh.rows);
        expect(after.places).toEqual(fresh.places);
      }
    }
  });
});

describe('a long conversation', () => {
  it('takes a word at a time without going through it anew', () => {
    const kinds = ['read', 'read', 'shell', 'edit', 'search'];
    const events = Array.from({ length: 2990 }, (_, i) => (i % 6 === 5 ? said(`b${i}`) : tool(`b${i}`, kinds[i % 5] as string, `f${i}.py`)));
    let timeline = mergeHistory(emptyTimeline(), numbered(...events, said('live', 'The', { done: false })));
    const states = Array.from({ length: 200 }, (_, i) => {
      timeline = applyEvent(timeline, { seq: 4000 + i, ts: 5_000_000 + i, kind: 'assistant_text', block_id: 'live', delta: ' word' } as SessionEvent);
      return timeline;
    });
    const rows = rowBuilder();
    const before = rows(input(states[0] as TimelineState));
    const started = performance.now();
    const after = states.map((state) => rows(input(state))).at(-1) as Rows;
    // A tenth of this on a slow machine; laying it out anew each time takes ten times it.
    expect(performance.now() - started).toBeLessThan(400);
    expect(after.places).toBe(before.places);
    const changed = after.rows.filter((row, index) => row !== before.rows[index]);
    expect(changed.map((row) => row.key)).toEqual(['live']);
  });
});
