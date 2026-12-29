import { useState, type ReactElement } from 'react';
import { EarlierSteps } from './blocks/EarlierSteps';
import { ItemView } from './blocks/ItemView';
import { LimitRow } from './blocks/LimitRow';
import { StepsRow } from './blocks/StepsRow';
import type { DrawnRow } from './foldRows';
import { stopParts } from './limitStop';
import type { TimelineHandlers } from './timelineHandlers';

interface Props {
  rows: readonly DrawnRow[];
  handlers: TimelineHandlers;
}

/** The rows of the transcript, of which an update draws its own only. */
export function RowList({ rows, handlers }: Props) {
  const [elementsOf] = useState(rowElements);
  return elementsOf(rows, handlers);
}

/**
 * Gives a row the element it had for as long as it is the same object, which it
 * is until something in it changes (`timelineRows.ts`). React passes over an
 * element it has drawn before without a look at it, so a word more at the end
 * of thousands of rows does not cost thousands of comparisons.
 */
function rowElements(): (rows: readonly DrawnRow[], handlers: TimelineHandlers) => ReactElement[] {
  let drawn = new WeakMap<DrawnRow, ReactElement>();
  let drawnBy: TimelineHandlers | null = null;
  return (rows, handlers) => {
    if (handlers !== drawnBy) drawn = new WeakMap();
    drawnBy = handlers;
    return rows.map((row) => {
      const element = drawn.get(row) ?? <TimelineRow key={row.key} row={row} handlers={handlers} />;
      drawn.set(row, element);
      return element;
    });
  };
}

/**
 * One row, in a wrapper the opening finds it by and the reading position reads
 * its place from; the wrapper draws no box of its own.
 */
function TimelineRow({ row, handlers }: { row: DrawnRow; handlers: TimelineHandlers }) {
  return (
    <div className="timeline-row" data-row-key={row.key} data-row-seq={seqOf(row)}>
      {row.kind === 'item' ? <ItemView item={row.item} handlers={handlers} /> : null}
      {row.kind === 'steps' ? <StepsRow row={row} handlers={handlers} /> : null}
      {row.kind === 'limit' ? <LimitRow row={row} /> : null}
      {row.kind === 'earlier' ? <EarlierSteps count={row.count} open={row.open} mark={row.mark} /> : null}
    </div>
  );
}

/** The place of the row's first block. A pending send has none in the transcript yet. */
function seqOf(row: DrawnRow): number | undefined {
  switch (row.kind) {
    case 'earlier':
      return row.seq;
    case 'item':
      return row.item.pending ? undefined : row.item.seq;
    case 'steps':
      return row.steps[0]?.item.seq;
    case 'limit':
      return stopParts(row)[0]?.seq;
  }
}
