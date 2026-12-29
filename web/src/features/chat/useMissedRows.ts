/**
 * How many rows the reader missed since they left the end of the transcript,
 * for the way back down (`docs/DESIGN.md` § "Reading position"). The number is
 * read off the rows as they are drawn, not added up as they come: the row of a
 * message that the queue takes goes again, and is no longer missed.
 */
import { useState } from 'react';
import type { TimelineDetail } from '../../protocol/types';
import type { TimelineItem } from '../../stores/timeline';
import { stopParts } from './limitStop';
import type { Row, Rows } from './timelineRows';
import { isUnfinished } from './turnUnderWay';

/** What the reader had before them as they left the end. */
interface Left {
  readonly detail: TimelineDetail;
  /** Every block that had a row. */
  readonly blocks: Rows['places'];
}

export function useMissedRows(
  { rows, places }: Pick<Rows, 'rows' | 'places'>,
  detail: TimelineDetail,
  following: boolean,
): number {
  const [left, setLeft] = useState<Left | null>(null);
  // Another level draws other rows, so the count starts again with it.
  const had = following ? null : left?.detail === detail ? left : { detail, blocks: places };
  if (had !== left) setLeft(had);
  return had === null ? 0 : missedRows(rows, had);
}

/** The rows under the last one the reader had, those that something came with. */
function missedRows(rows: readonly Row[], { detail, blocks }: Left): number {
  const last = rows.findLastIndex((row) => blocksOf(row).some(({ key }) => blocks.has(key)));
  return rows.slice(last + 1).filter((row) => detail === 'detailed' || hasCome(row)).length;
}

function blocksOf(row: Row): readonly TimelineItem[] {
  if (row.kind === 'item') return [row.item];
  return row.kind === 'limit' ? stopParts(row) : row.steps.map(({ item }) => item);
}

/**
 * Whether the row is there because something came. At Simple a step that has
 * not ended is told on the line under the rows; it has one of its own only
 * while nobody can say how it is doing — its computer is offline, or its turn
 * was over before it was — and going from the one to the other is no news.
 */
const hasCome = (row: Row): boolean =>
  row.kind !== 'steps' || row.steps.some(({ item }) => !isUnfinished(item.event));
