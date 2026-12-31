/**
 * What is in sight of a long list of sessions stays where it is while others come, go or change places
 * (`HoldPlace.tsx`), in a browser that holds on to what is at the upper edge by itself and in one that
 * does not. `session-rows.test.tsx` has the rows themselves.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen } from '@testing-library/react';
import { strings } from '../src/strings';
import {
  HEAD,
  holesInSight,
  layOut,
  OVER,
  ROW,
  rowsInSight,
  scrollPlace,
  scrollTo,
  topOf,
} from './listLayout';
import {
  activeOn,
  archivedOn,
  change,
  ci,
  hold,
  mac,
  minutesOld,
  nameOf,
  PLACES,
  remove,
  rowOf,
  showPage,
  titles,
} from './longList';
import { stubResizeObserver } from './resizes';

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.documentElement.scrollTop = 0;
});

/** Where the first row of an Archive stands before anything is scrolled: under the two heads. */
const START = OVER + 2 * HEAD;

const becomesTheNewest = (name: string): void => change(name, { updated_at: minutesOld(-1) });

describe.each([
  ['that holds on to what is in sight by itself', true],
  ['that does not', false],
])('in a browser %s', (_browser, anchors) => {
  beforeEach(() => {
    stubResizeObserver();
    layOut({ anchors });
  });

  describe.each(PLACES)('the middle of an Archive of 450 %s', (_, showList) => {
    beforeEach(() => {
      hold(archivedOn(mac, 450));
      showList();
      scrollTo(START + 220 * ROW + 11);
    });

    it.each<[string, () => void]>([
      ['one from below becomes the newest', () => becomesTheNewest(nameOf(400))],
      ['one from above becomes the oldest', () => change(nameOf(3), { updated_at: minutesOld(999) })],
      ['one above is no more', () => remove(nameOf(3))],
      ['one from below comes back to life', () => change(nameOf(400), { control: 'remote' })],
    ])('stays where it is when %s', (_change, happens) => {
      const before = titles(rowsInSight());
      const row = rowOf(nameOf(225));
      const at = topOf(row);

      happens();

      expect(topOf(row)).toBe(at);
      expect(titles(rowsInSight())).toEqual(before);
      expect(holesInSight()).toEqual([]);
    });

    it.each([
      ['the first row in it goes', [220]],
      ['the first two in it go', [220, 221]],
      ['one goes that has as many over it as under it', [227]],
    ])('stays where it is when %s to the top', (_rows, places) => {
      const row = rowOf(nameOf(222));
      const at = topOf(row);

      act(() => places.map((place) => nameOf(place)).forEach(becomesTheNewest));

      expect(topOf(row)).toBe(at);
      expect(holesInSight()).toEqual([]);
    });
  });

  it('shows what comes in at the top to someone who is there', () => {
    hold(archivedOn(mac, 450));
    showPage();
    becomesTheNewest(nameOf(400));
    expect(scrollPlace()).toBe(0);
    expect(titles(rowsInSight()).slice(0, 2)).toEqual([nameOf(400), nameOf(0)]);
  });

  describe('of a hundred active sessions', () => {
    const close = (place: number): void => change(nameOf(place), { control: 'none' });
    const topsOf = (...places: number[]): number[] =>
      places.map((place) => topOf(rowOf(nameOf(place))));

    beforeEach(() => {
      hold(activeOn(mac, 100));
      showPage();
      scrollTo(OVER + HEAD + 50 * ROW + 20);
      expect(topsOf(50, 51, 52, 53)).toEqual([-20, 44, 108, 172]);
    });

    it('leaves those over one that is closed where they are, and brings the next one into its place', () => {
      close(51);
      expect(topsOf(50, 52, 53)).toEqual([-20, 44, 108]);
    });

    it('leaves the others where they are when one is closed that the bar over the page hides', () => {
      close(50);
      expect(topsOf(51, 52, 53)).toEqual([44, 108, 172]);
    });
  });

  describe('the end of a long list, and more under it', () => {
    it.each<[string, () => void]>([
      ['the last row of the list becomes the newest', () => becomesTheNewest(nameOf(449))],
      ['the computer under it goes before it', () => becomesTheNewest(nameOf(20, ci))],
    ])('leaves the rows of the next computer where they are when %s', (_change, happens) => {
      hold([...archivedOn(mac, 450), ...archivedOn(ci, 30)]);
      showPage();
      scrollTo(START + 450 * ROW - 20);
      const row = rowOf(nameOf(3, ci));
      const at = topOf(row);

      happens();

      expect(topOf(row)).toBe(at);
    });

    it('leaves a head where it is that is pressed, and not what is under that', () => {
      const archived = activeOn(mac, 110).slice(100).map((s) => ({ ...s, control: 'none' as const }));
      hold([...activeOn(mac, 100), ...archived, ...archivedOn(ci, 30)]);
      showPage();
      scrollTo(OVER + HEAD + 100 * ROW - 20);
      const head = screen.getByRole('button', { name: strings.sessions.archiveGroup(10) });
      const at = topOf(head);

      for (const open of ['false', 'true']) {
        fireEvent.click(head);
        expect(head).toHaveAttribute('aria-expanded', open);
        expect(topOf(head)).toBe(at);
      }
    });
  });
});
