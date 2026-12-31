/** Where a list and its rows stand in the window, and what scrolls them there. */
import { visibleWindow } from '../../components/popoverPlacement';
import type { DrawnRow, Sight } from './rowsInSight';

const scrollers = new WeakMap<HTMLElement, HTMLElement>();

/** What scrolls a list, the same for as long as the list is there: the sidebar's column, or the page. */
export function scrollerOf(list: HTMLElement): HTMLElement {
  const scroller = scrollers.get(list) ?? findScroller(list);
  scrollers.set(list, scroller);
  return scroller;
}

function findScroller(list: HTMLElement): HTMLElement {
  for (let el = list.parentElement; el && el !== document.body; el = el.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(el).overflowY)) return el;
  }
  return document.documentElement;
}

export const isPage = (scroller: HTMLElement): boolean => scroller === document.documentElement;

export function sightOf(list: HTMLElement): Sight {
  const scroller = scrollerOf(list);
  return isPage(scroller)
    ? { top: 0, bottom: visibleWindow().height }
    : scroller.getBoundingClientRect();
}

/** The rows a long list has in the page. Each says where it belongs (`SessionLine`), and a gap does not. */
export const drawnRows = (list: HTMLElement): (DrawnRow & { row: Element })[] =>
  [...list.children]
    .filter((row) => row.hasAttribute('aria-posinset'))
    .map((row) => {
      const { top, bottom } = row.getBoundingClientRect();
      return { row, place: Number(row.getAttribute('aria-posinset')) - 1, top, bottom };
    });

/** The heads and the rows in sight of this list and of those around it, from the upper edge down. */
export function linesInSight(list: HTMLElement): { line: Element; top: number }[] {
  const sight = sightOf(list);
  return [...scrollerOf(list).querySelectorAll('.group-head, .session-item')].flatMap((line) => {
    const { top, bottom } = line.getBoundingClientRect();
    return bottom > sight.top && top < sight.bottom ? [{ line, top }] : [];
  });
}
