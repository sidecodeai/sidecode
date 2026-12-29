/**
 * A long run of steps, cut down to its end: when more than a few rows of steps
 * follow one another, the last ones are drawn under one line that says how many
 * steps came before them (`docs/DESIGN.md` § "The timeline").
 *
 * A row the reader has before them never goes away by itself. While they are
 * reading further up a run keeps the rows it was drawn with, and is cut again
 * once they are back at the latest; a row they opened stays for as long as it
 * is open.
 */
import type { Row, StepsRow } from './timelineRows';

/** The line that stands for the rows before the last ones of a run. */
export interface EarlierRow {
  readonly kind: 'earlier';
  readonly key: string;
  /** Where the run begins, for the reading position. */
  readonly seq: number;
  /** How many steps, not rows. */
  readonly count: number;
  /** Whether the reader asked for the rows, which then follow this line. */
  readonly open: boolean;
  /** A step of the run by which it is told apart, to open it or to close it again. */
  readonly mark: string;
}

export type DrawnRow = Row | EarlierRow;

export interface FoldedRows {
  readonly rows: readonly DrawnRow[];
  /** For each run, the first step after the cut: what the reader has before them. */
  readonly cuts: ReadonlySet<string>;
}

interface Reader {
  readonly atLatest: boolean;
  /** `cuts` as they were drawn last. */
  readonly cuts: ReadonlySet<string>;
  /** Steps whose details are open, or whose row's list is. */
  readonly opened: ReadonlySet<string>;
  /** The marks of the runs the reader asked to see whole. */
  readonly whole: ReadonlySet<string>;
}

/** A run longer than this is cut, to this many rows at its end. */
const LONG = 6;
const KEPT = 5;

/** The same rows and the same cuts come back as the objects that were passed in. */
export function foldRows(rows: readonly Row[], reader: Reader): FoldedRows {
  const drawn: DrawnRow[] = [];
  const cuts = new Set<string>();
  // Not told by the count: a run drawn whole gets a row more, one cut by two rows loses one.
  let folded = false;
  for (let start = 0; start < rows.length; ) {
    const run = runFrom(rows, start);
    if (run.length === 0) {
      drawn.push(rows[start] as Row);
      start += 1;
      continue;
    }
    const cut = cutOf(run, reader);
    cuts.add((run[cut] as StepsRow).key);
    if (cut > 0) {
      folded = true;
      const earlier = earlierRow(run, cut, reader.whole);
      drawn.push(earlier, ...(earlier.open ? run : run.slice(cut)));
    } else {
      drawn.push(...run);
    }
    start += run.length;
  }
  return {
    rows: folded ? drawn : rows,
    cuts: sameSet(cuts, reader.cuts) ? reader.cuts : cuts,
  };
}

/** The rows of steps that follow one another from here on, none if this is another kind of row. */
function runFrom(rows: readonly Row[], start: number): StepsRow[] {
  const run: StepsRow[] = [];
  for (let i = start; i < rows.length; i += 1) {
    const row = rows[i] as Row;
    if (row.kind !== 'steps') break;
    run.push(row);
  }
  return run;
}

/** How many rows of the run go behind the line; one alone would make room for nothing. */
function cutOf(run: readonly StepsRow[], { atLatest, cuts, opened }: Reader): number {
  if (run.length <= LONG) return 0;
  const last = firstWith(run, cuts);
  // Rows the reader opened behind the line are behind it because they closed it.
  const stays = atLatest || last === -1 ? firstWith(run, opened, Math.max(last, 0)) : last;
  const end = run.length - KEPT;
  const cut = stays === -1 ? end : Math.min(stays, end);
  return cut > 1 ? cut : 0;
}

/** The index of the first row, from `from` on, that has one of these steps, or -1. */
const firstWith = (run: readonly StepsRow[], keys: ReadonlySet<string>, from = 0): number =>
  run.findIndex((row, index) => index >= from && row.steps.some(({ item }) => keys.has(item.key)));

function earlierRow(run: readonly StepsRow[], cut: number, whole: ReadonlySet<string>): EarlierRow {
  const steps = run.flatMap((row) => row.steps.map(({ item }) => item.key));
  const asked = whole.size === 0 ? undefined : steps.find((key) => whole.has(key));
  const first = run[0] as StepsRow;
  return {
    kind: 'earlier',
    key: `earlier:${first.key}`,
    seq: first.steps[0]?.item.seq ?? 0,
    count: run.slice(0, cut).reduce((sum, row) => sum + row.steps.length, 0),
    open: asked !== undefined,
    // The last row behind the line: it stays in the run whatever joins either end.
    mark: asked ?? (run[cut - 1] as StepsRow).key,
  };
}

const sameSet = (a: ReadonlySet<string>, b: ReadonlySet<string>): boolean =>
  a.size === b.size && [...a].every((key) => b.has(key));
