/**
 * A long list of sessions has the rows near what is in sight, and gaps as tall as the others
 * (`SessionRows.tsx`). Nobody should be able to tell but by how quick it is: no row is missing and none
 * stands anywhere else. `rowsInSight.test.ts` has the rule itself, `session-rows-place.test.tsx` that
 * nothing moves under the reader's eyes, and `session-rows-held.test.tsx` the rows that stay wherever the
 * list is scrolled.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type * as SessionsStore from '../src/stores/sessions';
import { strings } from '../src/strings';
import {
  contentHeight,
  HEAD,
  holesInSight,
  layOut,
  layOutAnew,
  nextFrame,
  OVER,
  putAt,
  ROW,
  rowsInSight,
  sayScrolled,
  scrollPlace,
  scrollTo,
  scrollToEnd,
  topOf,
} from './listLayout';
import {
  activeList,
  activeOn,
  archive,
  archivedOn,
  change,
  changeAll,
  ci,
  drawn,
  draws,
  hold,
  mac,
  minutesOld,
  nameOf,
  names,
  PLACES,
  rowOf,
  showPage,
  showSidebar,
  titleOf,
  titles,
} from './longList';
import { resized, stubResizeObserver } from './resizes';

/** One call for every row that React goes through, whether it is drawn again or not. */
const { passed } = vi.hoisted(() => ({ passed: vi.fn() }));

vi.mock('../src/stores/sessions', async (original) => {
  const real = await original<typeof SessionsStore>();
  return {
    ...real,
    showsUnseenDot: (...given: Parameters<typeof real.showsUnseenDot>) => {
      passed(given[0].title);
      return real.showsUnseenDot(...given);
    },
  };
});

beforeEach(() => stubResizeObserver());

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.documentElement.scrollTop = 0;
});

/** Where the first row of an Archive stands before anything is scrolled: under the two heads. */
const START = OVER + 2 * HEAD;
const WHOLE_LENGTH = START + 450 * ROW;

describe.each(PLACES)('an Archive of 450 %s', (_, showList) => {
  beforeEach(() => {
    layOut();
    hold(archivedOn(mac, 450));
    showList();
  });

  it('has the first rows and the last, and is as long as with all of them', () => {
    expect(drawn(archive())).toEqual([...names(0, 30), nameOf(449)]);
    expect(contentHeight()).toBe(WHOLE_LENGTH);
    expect(holesInSight()).toEqual([]);
  });

  it.each([
    ['the middle', START + 220 * ROW + 11],
    ['the end', WHOLE_LENGTH - 900],
  ])('has the rows of %s once it is scrolled there, each where it belongs', (_place, down) => {
    scrollTo(down);

    const rows = rowsInSight();
    const first = Math.floor((down - START) / ROW);
    const end = Math.min(450, Math.ceil((down - START + 900) / ROW));
    expect(titles(rows)).toEqual(names(first, end));
    expect(topOf(rows[0]!)).toBe(START + first * ROW - down);
    expect(holesInSight()).toEqual([]);
    expect(drawn(archive()).length).toBeLessThan(55);
    expect(contentHeight()).toBe(WHOLE_LENGTH);
  });

  it('has them in the frame that a scroll is said in, and reads nothing of the page until then', () => {
    // Outside of `act`, which would wait for whatever React puts off.
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', false);
    const measured = vi.mocked(Element.prototype.getBoundingClientRect).mockClear();
    putAt(START + 220 * ROW);
    sayScrolled();
    // Once a page was laid out inside a scroll event, Safari 27.0 holds nothing of it in place any more.
    expect(measured).not.toHaveBeenCalled();
    expect(holesInSight()).not.toEqual([]);

    nextFrame();
    expect(titles(rowsInSight())).toEqual(names(220, 235));
    expect(holesInSight()).toEqual([]);
  });

  it('looks once in a frame, however often a scroll is said before it', () => {
    scrollTo(5000);
    const first = rowOf(nameOf(0));
    const measured = vi.mocked(Element.prototype.getBoundingClientRect).mockClear();
    for (const down of [5001, 5002, 5003]) {
      putAt(down);
      sayScrolled();
    }
    act(nextFrame);
    expect(measured.mock.contexts.filter((el) => el === first)).toHaveLength(1);
  });

  it('has the rows of the list as it is by then when that changes between a scroll and its frame', () => {
    scrollTo(START + 100 * ROW);
    sayScrolled();
    // The oldest is the newest now, and so on.
    changeAll(({ updated_at }) => ({ updated_at: minutesOld(449) + minutesOld(0) - updated_at }));
    act(nextFrame);
    expect(holesInSight()).toEqual([]);
  });

  it('has those of the place a browser puts it back to, before that says it has scrolled', () => {
    putAt(START + 220 * ROW);
    expect(holesInSight()).not.toEqual([]);
    act(() => {
      resized(archive());
      // What React puts off waits for the end of this outer `act`.
      expect(titles(rowsInSight())).toEqual(names(220, 235));
    });
    expect(holesInSight()).toEqual([]);
  });

  it('has them in order and none twice, wherever it is scrolled', () => {
    for (let down = 0; down < 450 * ROW; down += 1900) {
      scrollTo(down);
      const places = drawn(archive()).map((title) => Number.parseInt(title, 10));
      expect(places).toEqual([...new Set(places)].sort((a, b) => a - b));
      expect(holesInSight()).toEqual([]);
      expect(contentHeight()).toBe(WHOLE_LENGTH);
    }
  });

  it('is drawn again once in ten rows of a scroll, and not with every pixel', () => {
    scrollTo(5000);
    draws.mockClear();
    for (let down = 5000; down <= 5000 + 10 * ROW; down += 8) scrollTo(down);
    // Of 81 scrolls, one brings the upper end of what is drawn to its next step and one the lower end.
    // React goes through the list once more after each before it knows that nothing has changed.
    expect(draws.mock.calls.length).toBeGreaterThan(0);
    expect(draws.mock.calls.length).toBeLessThanOrEqual(4);
  });

  it('says how many rows it has, and which one each is', () => {
    scrollTo(START + 220 * ROW);
    expect(rowOf(nameOf(220))).toHaveAttribute('aria-posinset', '221');
    expect(rowOf(nameOf(220))).toHaveAttribute('aria-setsize', '450');
    // The gaps are nothing to a screen reader.
    expect(within(archive()).getAllByRole('listitem')).toHaveLength(drawn(archive()).length);
  });

  it('has more of them in a taller window', () => {
    scrollTo(5000);
    layOutAnew({ window: 3000 });
    expect(holesInSight()).not.toEqual([]);

    fireEvent(window, new Event('resize'));
    expect(holesInSight()).toEqual([]);
  });

  it('takes the height of its rows with larger text', () => {
    layOutAnew({ row: () => 77.25 });
    resized(archive());

    expect(contentHeight()).toBeCloseTo(START + 450 * 77.25);
    scrollToEnd();
    expect(titles(rowsInSight()).at(-1)).toBe(nameOf(449));
    expect(holesInSight()).toEqual([]);
  });

  it('does not move what is in sight when a row above turns out to be taller than the others', () => {
    layOutAnew({ row: (row) => (titleOf(row) === nameOf(195) ? 104 : ROW) });
    scrollTo(START + 215 * ROW);
    expect(rowOf(nameOf(195))).toBeUndefined();
    const row = rowOf(nameOf(215));

    scrollTo(scrollPlace() - 6 * ROW);

    expect(rowOf(nameOf(195))).toBeInTheDocument();
    expect(topOf(row)).toBe(6 * ROW);
    expect(holesInSight()).toEqual([]);
  });

  it('goes through the one row that an update is about', () => {
    passed.mockClear();
    change(nameOf(4), { title: 'Another name' });
    expect(rowOf('Another name')).toBeInTheDocument();
    expect(new Set(passed.mock.calls.flat())).toEqual(new Set(['Another name']));
  });

  it('has the one row that a search finds, and all of them again after it', async () => {
    scrollTo(5000);
    const search = screen.getByRole('searchbox');
    await userEvent.type(search, '417');
    expect(drawn(archive())).toEqual([nameOf(417)]);
    expect(rowOf(nameOf(417))).not.toHaveAttribute('aria-setsize');
    scrollTo(0);

    await userEvent.clear(search);
    expect(contentHeight()).toBe(WHOLE_LENGTH);
    expect(titles(rowsInSight())).toEqual(names(0, 12));
    expect(holesInSight()).toEqual([]);
  });

  it('is there again when its head is pressed twice', () => {
    const head = screen.getByRole('button', { name: strings.sessions.archiveGroup(450) });
    fireEvent.click(head);
    expect(document.querySelector('.session-item')).toBeNull();
    fireEvent.click(head);
    expect(drawn(archive())).toEqual([...names(0, 30), nameOf(449)]);
  });
});

it('has the rows near what the column beside a conversation shows, and not the taller window', () => {
  layOut({ column: 300 });
  hold(archivedOn(mac, 450));
  showSidebar();
  scrollTo(START + 220 * ROW);
  expect(drawn(archive())).toEqual([nameOf(0), ...names(210, 240), nameOf(449)]);
});

describe('two long lists, one under the other', () => {
  beforeEach(() => {
    layOut();
    hold([...archivedOn(mac, 450), ...archivedOn(ci, 100)]);
    showSidebar();
  });

  it('have their rows where one ends and the other begins', () => {
    expect(drawn(archive(ci))).toEqual([nameOf(0, ci), nameOf(99, ci)]);

    scrollTo(WHOLE_LENGTH - 5 * ROW);
    expect(titles(rowsInSight())).toEqual([...names(445, 450), ...names(0, 8, ci)]);
    expect(holesInSight()).toEqual([]);

    scrollToEnd();
    expect(drawn(archive())).toEqual([nameOf(0), nameOf(449)]);
  });

  it('have those that come into sight when the first is folded', () => {
    fireEvent.click(screen.getByRole('button', { name: strings.sessions.archiveGroup(450) }));
    expect(titles(rowsInSight())).toEqual(names(0, 11, ci));
    expect(holesInSight()).toEqual([]);
  });
});

describe('the active sessions of a computer', () => {
  it('are drawn by the same rule when there are more than sixty', () => {
    layOut();
    hold(activeOn(mac, 100));
    showPage();
    expect(drawn(activeList())).toEqual([...names(0, 30), nameOf(99)]);
    expect(contentHeight()).toBe(OVER + HEAD + 100 * ROW);
  });

  it('are all there up to sixty, with nothing said of their places and none of them measured', () => {
    layOut();
    hold(activeOn(mac, 60));
    showPage();
    scrollTo(1500);

    expect(drawn(activeList())).toEqual(names(0, 60));
    expect(activeList().children).toHaveLength(60);
    expect(rowOf(nameOf(0))).not.toHaveAttribute('aria-posinset');
    expect(rowOf(nameOf(0))).not.toHaveAttribute('aria-setsize');
    const measured = vi.mocked(Element.prototype.getBoundingClientRect).mock.contexts as Element[];
    expect(measured.filter((el) => activeList().contains(el))).toEqual([]);
  });
});

it('has gaps that a browser does not hold on to', () => {
  // It would follow one that grows or shrinks, and jsdom knows nothing of that.
  const css = readFileSync(join(process.cwd(), 'src', 'features', 'sessions', 'sessionLine.css'), 'utf8');
  expect(css).toMatch(/\.session-rows-gap \{\s*overflow-anchor: none;/);
});

describe('a page that is not laid out, as one that is not shown', () => {
  it.each(PLACES)('has a first screenful of the list %s, and room for the others', (_, showList) => {
    hold(archivedOn(mac, 450));
    showList();
    expect(drawn(archive())).toEqual([...names(0, 30), nameOf(449)]);
    expect(archive().querySelector('.session-rows-gap')).toHaveStyle({ height: `${419 * ROW}px` });
  });
});
