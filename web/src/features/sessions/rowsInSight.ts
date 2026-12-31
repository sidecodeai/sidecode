/**
 * Which rows of a long list are drawn: those near what is in sight. For the others there are gaps, each
 * as tall as the rows it stands for, so the list is as long as with all of them in it and no row stands
 * anywhere else. `useRowsInSight.ts` measures and `SessionRows.tsx` draws.
 */

/** A list of no more rows than this has them all, and nothing of it is measured. */
export const WHOLE = 60;

/** How many rows are ready on either side of those in sight, and how many come and go at a time. */
const STEP = 10;

/** A row at the app's own text size (`--row-h`), which one is taken for until it was measured. */
export const ROW_PX = 64;

/** A row that is drawn: which one of the list it is, counted from 0, and where it stands. */
export interface DrawnRow {
  place: number;
  top: number;
  bottom: number;
}

/** From where to where the list can be seen, in the same measure as its rows. */
export interface Sight {
  top: number;
  bottom: number;
}

/** A row to draw, and how tall those left out before it are together. */
export interface RowToDraw {
  place: number;
  gap: number;
}

/** Larger text makes every row taller alike, and what is more than that belongs to a single one. */
export const rowHeight = (drawn: readonly DrawnRow[]): number =>
  drawn.length === 0 ? 0 : Math.min(...drawn.map(({ top, bottom }) => bottom - top));

/**
 * The places of the rows near what is in sight, from the first up to the second and without that one.
 * They are counted from where the drawn rows really stand, so a row that is taller than the others
 * leaves no hole.
 */
export function placesNear(drawn: readonly DrawnRow[], sight: Sight): [from: number, to: number] {
  const reach = STEP * rowHeight(drawn);
  const top = sight.top - reach;
  const bottom = sight.bottom + reach;
  const first = drawn[0];
  const last = drawn.at(-1);
  if (!first || !last || first.top >= bottom || last.bottom <= top) return [0, 0];
  return [stepOf(placeAt(top, drawn)), stepOf(placeAt(bottom, drawn)) + STEP];
}

const stepOf = (place: number): number => place - (place % STEP);

/** Which row stands at `y`, or the nearest. Those left out share the room up to the next one drawn. */
function placeAt(y: number, drawn: readonly DrawnRow[]): number {
  const at = Math.max(0, drawn.findLastIndex(({ top }) => top <= y));
  const row = drawn[at]!;
  const next = drawn[at + 1];
  if (!next || y <= row.top) return row.place;
  const passed = (y - row.top) / (next.top - row.top);
  return row.place + Math.floor(passed * (next.place - row.place));
}

export const withGaps = (places: readonly number[], height: number): RowToDraw[] =>
  places.map((place, at) => ({ place, gap: (place - (places[at - 1] ?? -1) - 1) * height }));

/** A page that is not laid out, as while it is not shown, is taken for one with the list at its top. */
export const rowsAtTop = (count: number): DrawnRow[] =>
  [0, count - 1].map((place) => ({ place, top: place * ROW_PX, bottom: (place + 1) * ROW_PX }));
