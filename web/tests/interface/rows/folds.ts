/** A long run of steps, cut down to its end. */
import { createElement } from 'react';
import { ask } from '../cases';
import { EarlierSteps } from '../../../src/features/chat/blocks/EarlierSteps';
import { foldRows, type DrawnRow } from '../../../src/features/chat/foldRows';
import { rowBuilder } from '../../../src/features/chat/timelineRows';
import { applyEvents, emptyTimeline, type TimelineState } from '../../../src/stores/timeline';
import { endedAtLimit } from '../../limitStops';
import { lineOf } from '../drawn';
import { asked, numbered, said, tool, type Event } from '../events';
import { keyAt, rowOf } from './conversation';

interface Reader {
  readonly atLatest: boolean;
  readonly cuts: readonly number[];
  readonly opened: readonly number[];
  readonly whole: readonly number[];
}

const run = (name: string, events: readonly Event[], more: Partial<Reader> = {}) => ({
  name,
  events: numbered(...events),
  reader: { atLatest: true, cuts: [], opened: [], whole: [], ...more } as Reader,
});

/** Steps that never share a row, one after another: s1, s2, … */
const steps = (from: number, to: number): Event[] =>
  Array.from({ length: to - from + 1 }, (_, i) => tool(`s${from + i}`, (from + i) % 2 === 0 ? 'read' : 'shell', `x${from + i}`));

const reads = ['r1', 'r2', 'r3'].map((id) => tool(id, 'read', `${id}.py`));

const QUESTIONS = [
  run('six rows are drawn whole', [asked('u'), ...steps(1, 6), said('a')]),
  run('of nine the last five are drawn', [asked('u'), ...steps(1, 9), said('a')]),
  run('the steps that went are counted, not the rows they shared', [tool('w', 'web', 'x'), ...reads, ...steps(1, 5)]),
  run('a run ends at whatever is drawn between two steps', [
    ...steps(1, 7),
    said('a'),
    ...steps(8, 12),
    said('b'),
    ...steps(13, 20),
  ]),
  run('a stop at the usage limit ends a run too', [...steps(1, 7), endedAtLimit({ resets_at: null })]),
  run('the reader asked for the beginning', steps(1, 9), { whole: [4] }),
  run('more steps came at the end of a run the reader has whole', steps(1, 12), { whole: [4] }),
  run('a seventh row while the reader is at the latest', steps(1, 7), { cuts: [1] }),
  run('an eighth', steps(1, 8), { cuts: [3] }),
  run('more steps while the reader is further up, who keeps the rows there were', steps(1, 12), { atLatest: false, cuts: [3] }),
  run('the same once the reader is back at the latest', steps(1, 12), { cuts: [3] }),
  run('a run that began while the reader was further up', [asked('u'), ...steps(1, 9)], { atLatest: false, cuts: [2] }),
  run('an older page brings the beginning of a run the reader has before them', [...steps(1, 14), said('a')], {
    atLatest: false,
    cuts: [11],
  }),
  run('a step that is open keeps its row and those after it', steps(1, 9), { cuts: [1], opened: [3] }),
  run('the same once it is closed', steps(1, 9), { cuts: [3] }),
  run('a step that is open behind the line does not bring its row back', steps(1, 9), { cuts: [5], opened: [1] }),
  run('one row alone is not worth a line', steps(1, 7), { cuts: [1], opened: [2] }),
];

export const folds = ask(QUESTIONS, ({ events, reader }) => {
  const timeline = applyEvents(emptyTimeline(), events);
  const keys = (seqs: readonly number[]) => new Set(seqs.map((seq) => keyAt(timeline, seq)));
  const { rows } = rowBuilder()({ timeline, detail: 'simple', turnSince: null, kept: new Set() });
  const folded = foldRows(rows, {
    atLatest: reader.atLatest,
    cuts: keys(reader.cuts),
    opened: keys(reader.opened),
    whole: keys(reader.whole),
  });
  return {
    rows: folded.rows.map((row) => foldedRow(row, timeline)),
    cuts: [...folded.cuts].map((key) => timeline.items[key]?.seq),
  };
});

function foldedRow(row: DrawnRow, { items }: TimelineState): object {
  if (row.kind === 'steps') return { kind: 'steps', seq: row.steps[0]?.item.seq };
  if (row.kind !== 'earlier') return rowOf(row, null, 0);
  const { kind, seq, count, open, mark } = row;
  return { kind, seq, count, open, mark: items[mark]?.seq, says: lineOf(createElement(EarlierSteps, { count, open, mark })) };
}
