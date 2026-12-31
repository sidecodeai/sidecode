/**
 * Which rows of a long list are drawn (`rowsInSight.ts`), in a page of 450 rows of 64 px and a window of
 * 900 px. What a page does with them is in `session-rows.test.tsx`.
 */
import { describe, expect, it } from 'vitest';
import {
  placesNear,
  ROW_PX,
  rowHeight,
  rowsAtTop,
  withGaps,
  type DrawnRow,
} from '../src/features/sessions/rowsInSight';

const COUNT = 450;
const SIGHT = { top: 0, bottom: 900 };

/** The rows at these places, in a list whose first row stands at `top` and whose others are drawn evenly. */
const drawn = (top: number, places: number[], height = 64): DrawnRow[] =>
  places.map((place) => ({
    place,
    top: top + place * height,
    bottom: top + (place + 1) * height,
  }));

const ends = (top: number, height?: number) => drawn(top, [0, COUNT - 1], height);

describe('the rows near what is in sight', () => {
  it('are a first screenful and ten more where the list begins at the top', () => {
    // 900 px show rows 0 to 14, and the ten after those end in the third step.
    expect(placesNear(ends(0), SIGHT)).toEqual([0, 30]);
  });

  it('are those around the middle, ten or more on either side', () => {
    // Rows 218 to 232 are in sight.
    expect(placesNear(ends(-14_000), SIGHT)).toEqual([200, 250]);
  });

  it('are the last ones at the end', () => {
    // Rows 435 to 449 are in sight.
    expect(placesNear(ends(900 - COUNT * 64), SIGHT)).toEqual([420, 450]);
  });

  it('begin with the first in a list that begins below others', () => {
    // 400 px are left of the window, for rows 0 to 6.
    expect(placesNear(ends(500), SIGHT)).toEqual([0, 20]);
    // It is still under the window, though near it.
    expect(placesNear(ends(1000), SIGHT)).toEqual([0, 10]);
  });

  it('are none in a list that is further away than ten rows', () => {
    expect(placesNear(ends(900 + 640), SIGHT)).toEqual([0, 0]);
    expect(placesNear(ends(-640 - COUNT * 64), SIGHT)).toEqual([0, 0]);
  });

  it('are more in a taller window', () => {
    expect(placesNear(ends(-14_000), { top: 0, bottom: 2000 })).toEqual([200, 270]);
  });

  it('are counted by the height the rows have, whatever that is', () => {
    // At 77.5 px a row, 14 000 px down is row 180, and ten rows are 775 px.
    expect(placesNear(ends(-14_000, 77.5), SIGHT)).toEqual([170, 210]);
  });

  it('are the same however many of them are drawn already', () => {
    const near = Array.from({ length: 50 }, (_, i) => 200 + i);
    expect(placesNear(drawn(-14_000, [0, ...near, COUNT - 1]), SIGHT)).toEqual([200, 250]);
  });

  it('are counted from where the drawn ones stand, one of which is taller than the others', () => {
    // Rows 200 to 249 are drawn, and each is 100 px taller than those that are not.
    const top = -(200 * 64);
    const tall = Array.from({ length: 50 }, (_, i) => {
      const at = top + 200 * 64 + i * 164 - 3000;
      return { place: 200 + i, top: at, bottom: at + 164 };
    });
    const before = { place: 0, top: top - 3000, bottom: top - 3000 + 64 };
    const end = tall.at(-1)!.bottom + (COUNT - 251) * 64;
    const last = { place: COUNT - 1, top: end, bottom: end + 64 };
    // 3000 px into them is row 218, and ten rows are as tall as the lowest one says.
    expect(placesNear([before, ...tall, last], SIGHT)).toEqual([210, 230]);
  });

  it('do not change once they are drawn, whatever height they turn out to have', () => {
    // The anchor of the reader's eyes is row 220, at the top of the window, with taller rows over it.
    const at = (place: number): number =>
      place >= 220 ? (place - 220) * 64 : (place - 220) * 64 - (220 - Math.max(place, 200)) * 20;
    const rows = (places: number[]) =>
      places.map((place) => ({ place, top: at(place), bottom: at(place + 1) }));
    const near = (from: number, to: number) => Array.from({ length: to - from }, (_, i) => from + i);

    const [from, to] = placesNear(rows([0, ...near(200, 250), COUNT - 1]), SIGHT);
    expect(placesNear(rows([0, ...near(from, to), COUNT - 1]), SIGHT)).toEqual([from, to]);
  });
});

describe('a page that is not laid out', () => {
  it('has a first screenful of the list, and never nothing', () => {
    expect(rowHeight(drawn(0, [0, 449], 0))).toBe(0);
    expect(rowHeight([])).toBe(0);
    expect(placesNear(rowsAtTop(COUNT), { top: 0, bottom: 768 })).toEqual([0, 30]);
    expect(placesNear(rowsAtTop(COUNT), { top: 0, bottom: 0 })).toEqual([0, 20]);
  });
});

describe('the gaps', () => {
  it('stand for the rows left out, so that the list is as long as with all of them', () => {
    const places = [0, 7, 200, 201, 202, 449];
    const rows = withGaps(places, 77.25);

    expect(rows.map(({ gap }) => gap / 77.25)).toEqual([0, 6, 192, 0, 0, 246]);
    const length = rows.reduce((sum, { gap }) => sum + gap + 77.25, 0);
    expect(length).toBeCloseTo(COUNT * 77.25);
  });

  it('are as tall as the lowest row says, a single taller one being an exception', () => {
    expect(rowHeight([...drawn(0, [0], 84), ...drawn(0, [1, 2, 3])])).toBe(ROW_PX);
  });
});
