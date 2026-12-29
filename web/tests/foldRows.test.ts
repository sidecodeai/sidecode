/**
 * A long run of steps cut to its end, and the promise that goes with it: a row
 * the reader has before them does not go away by itself.
 */
import { describe, expect, it } from 'vitest';
import { foldRows, type DrawnRow, type FoldedRows } from '../src/features/chat/foldRows';
import { rowBuilder, type Row } from '../src/features/chat/timelineRows';
import { asked, said, timelineOf, tool } from './timelineItems';

const NONE: ReadonlySet<string> = new Set();
const KINDS = ['read', 'shell'];

const rowsOf = (...events: Record<string, unknown>[]): readonly Row[] =>
  rowBuilder()({ timeline: timelineOf(...events), detail: 'simple', turnSince: null, kept: NONE }).rows;

/** Steps that never share a row, one after another: s1, s2, … */
const steps = (from: number, to: number): Record<string, unknown>[] =>
  Array.from({ length: to - from + 1 }, (_, i) => tool(`s${from + i}`, KINDS[(from + i) % 2] as string, `x${from + i}`));

interface Reader {
  atLatest?: boolean;
  before?: FoldedRows;
  opened?: string[];
  whole?: string[];
}

const fold = (rows: readonly Row[], { atLatest = true, before, opened = [], whole = [] }: Reader = {}): FoldedRows =>
  foldRows(rows, { atLatest, cuts: before?.cuts ?? NONE, opened: new Set(opened), whole: new Set(whole) });

const names = ({ rows }: FoldedRows): string[] =>
  rows.map((row: DrawnRow) => (row.kind === 'earlier' ? `${row.open ? 'less' : 'more'} ${row.count}` : row.key));

describe('a run of steps', () => {
  it('is drawn whole up to six rows', () => {
    const rows = rowsOf(asked('u'), ...steps(1, 6), said('a'));
    const folded = fold(rows);
    expect(folded.rows).toBe(rows);
  });

  it('is cut to its last five rows when it is longer', () => {
    expect(names(fold(rowsOf(asked('u'), ...steps(1, 9), said('a'))))).toEqual([
      'u',
      'more 4',
      's5',
      's6',
      's7',
      's8',
      's9',
      'a',
    ]);
  });

  it('counts the steps that went, not the rows they shared', () => {
    const reads = ['r1', 'r2', 'r3'].map((id) => tool(id, 'read', `${id}.py`));
    expect(names(fold(rowsOf(tool('w', 'web', 'x'), ...reads, ...steps(1, 5))))[0]).toBe('more 4');
  });

  it('ends at whatever is drawn between two steps', () => {
    const folded = fold(rowsOf(...steps(1, 7), said('a'), ...steps(8, 12), said('b'), ...steps(13, 20)));
    expect(names(folded)).toEqual([
      ...['more 2', 's3', 's4', 's5', 's6', 's7', 'a'],
      ...['s8', 's9', 's10', 's11', 's12', 'b'],
      ...['more 3', 's16', 's17', 's18', 's19', 's20'],
    ]);
  });

  it('is brought back by the line that stands for its beginning, which stays to put it away again', () => {
    const rows = rowsOf(...steps(1, 9));
    const line = fold(rows).rows[0];
    const mark = line?.kind === 'earlier' ? line.mark : '';
    expect(names(fold(rows, { whole: [mark] }))).toEqual(['less 4', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 's8', 's9']);
    // More steps come at its end, and an older page at its beginning.
    expect(names(fold(rowsOf(...steps(1, 12)), { whole: [mark] }))[0]).toBe('less 7');
    expect(names(fold(rowsOf(...steps(0, 9)), { whole: [mark] }))[0]).toBe('less 5');
  });

  it('keeps its line where another run is cut by as many rows as the open one gained', () => {
    const rows = rowsOf(...steps(1, 7), said('a'), ...steps(8, 14));
    const line = fold(rows).rows[0];
    const mark = line?.kind === 'earlier' ? line.mark : '';
    const folded = names(fold(rows, { whole: [mark] }));
    expect(folded).toHaveLength(rows.length);
    expect(folded.filter((name) => / /.test(name))).toEqual(['less 2', 'more 2']);
  });
});

describe('what the reader has before them', () => {
  it('goes behind the line as steps come while they are at the latest', () => {
    const six = fold(rowsOf(...steps(1, 6)));
    const seven = fold(rowsOf(...steps(1, 7)), { before: six });
    expect(names(seven)).toEqual(['more 2', 's3', 's4', 's5', 's6', 's7']);
    expect(names(fold(rowsOf(...steps(1, 8)), { before: seven }))[0]).toBe('more 3');
  });

  it('stays while they read further up, and goes once they are back', () => {
    const seven = fold(rowsOf(...steps(1, 7)));
    const longer = rowsOf(...steps(1, 12));
    const reading = fold(longer, { before: seven, atLatest: false });
    expect(names(reading)).toEqual(['more 2', ...Array.from({ length: 10 }, (_, i) => `s${i + 3}`)]);
    expect(names(fold(longer, { before: reading, atLatest: false }))).toEqual(names(reading));
    expect(names(fold(longer, { before: reading }))[0]).toBe('more 7');
  });

  it('is a whole run that began while they were reading further up', () => {
    const before = fold(rowsOf(asked('u')), { atLatest: false });
    let folded = fold(rowsOf(asked('u'), ...steps(1, 1)), { before, atLatest: false });
    for (let n = 2; n <= 9; n += 1) folded = fold(rowsOf(asked('u'), ...steps(1, n)), { before: folded, atLatest: false });
    expect(names(folded)).toHaveLength(10);
  });

  it('stays when an older page brings the beginning of its run', () => {
    const before = fold(rowsOf(...steps(11, 14), said('a')), { atLatest: false });
    const older = fold(rowsOf(...steps(1, 14), said('a')), { before, atLatest: false });
    expect(names(older)).toEqual(['more 9', 's10', 's11', 's12', 's13', 's14', 'a']);
  });

  it('stays where a step is open, until it is closed', () => {
    const six = fold(rowsOf(...steps(1, 6)));
    const open = fold(rowsOf(...steps(1, 9)), { before: six, opened: ['s3'] });
    expect(names(open)).toEqual(['more 2', 's3', 's4', 's5', 's6', 's7', 's8', 's9']);
    expect(names(fold(rowsOf(...steps(1, 9)), { before: open }))[0]).toBe('more 4');
  });

  it('is not held back by a step that is open behind the line', () => {
    const rows = rowsOf(...steps(1, 9));
    const before = fold(rows);
    // Opened while the whole run was drawn, which the reader then put away.
    expect(names(fold(rows, { before, opened: ['s1'] }))[0]).toBe('more 4');
  });
});

describe('what it gives back', () => {
  it('is the same cuts for the same rows, so that keeping them settles at once', () => {
    const rows = rowsOf(asked('u'), ...steps(1, 9), said('a'), ...steps(10, 12));
    for (const atLatest of [true, false]) {
      for (const opened of [[], ['s1'], ['s4'], ['s9']]) {
        const first = fold(rows, { atLatest, opened });
        const second = fold(rows, { atLatest, opened, before: first });
        expect(second.cuts).toBe(first.cuts);
        expect(names(second)).toEqual(names(first));
      }
    }
  });
});
