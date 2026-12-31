/**
 * jsdom lays nothing out. This stands the session lists of a page one under another, the heads of their
 * groups, their rows and their gaps, each as tall as it says or as a test has it, and scrolls them: the
 * sidebar's column, which is its own scroller, or the page. A test says when the next frame comes.
 */
import { act } from '@testing-library/react';
import { vi } from 'vitest';

/** What stands over the first group: a page's title and its search, or the padding of the column. */
export const OVER = 70;
export const HEAD = 34;
export const ROW = 64;

/** What holds the groups: the column scrolls by itself, and the other with the page. */
const COLUMN = 'sidebar-list';
const ON_PAGE = 'sessions-list';

interface Layout {
  window: number;
  /** The sidebar's column, which is as tall as the window unless a test says otherwise. */
  column?: number;
  row: (row: Element) => number;
  /** Whether the browser holds on to the head or the row at the upper edge when what is above it changes. */
  anchors: boolean;
}

let layout: Layout;
/** The heads and rows that were whole in sight in the last frame. Such a browser holds on to the first. */
let whole: { line: Element; top: number }[] = [];
/** How far down it was then, or has gone since then to hold on. */
let heldAt = 0;
/** What waits for the next animation frame, and how many have been asked for. */
const frames = new Map<number, FrameRequestCallback>();
let asked = 0;

const groupsNow = (): Element =>
  document.getElementsByClassName(COLUMN)[0] ?? document.getElementsByClassName(ON_PAGE)[0]!;

const isColumn = (el: Element): boolean => el.classList.contains(COLUMN);

const scrollerOf = (groups: Element): Element =>
  isColumn(groups) ? groups : document.documentElement;

/** Lays the page out, until `vi.restoreAllMocks` and `vi.unstubAllGlobals`. */
export function layOut(given: Partial<Layout> = {}): void {
  layout = { window: 900, row: () => ROW, anchors: false, ...given };
  whole = [];
  frames.clear();
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
    asked += 1;
    frames.set(asked, callback);
    return asked;
  });
  vi.stubGlobal('cancelAnimationFrame', (id: number) => frames.delete(id));
  vi.stubGlobal('innerHeight', layout.window);
  const computed = window.getComputedStyle.bind(window);
  vi.spyOn(window, 'getComputedStyle').mockImplementation((el, pseudo) =>
    isColumn(el) ? ({ overflowY: 'auto' } as CSSStyleDeclaration) : computed(el, pseudo),
  );
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    if (layout.anchors) holdOn();
    return boxOf(this);
  });
}

/** Changes what the page is laid out by, as a taller window does, or larger text. */
export function layOutAnew(given: Partial<Layout>): void {
  layout = { ...layout, ...given };
  vi.stubGlobal('innerHeight', layout.window);
}

/** A head and a row have a height, a gap says its own, and a list or a group is as tall as what is in it. */
function heightOf(el: Element): number {
  if (el.classList.contains('group-head')) return HEAD;
  if (el.classList.contains('session-item')) return layout.row(el);
  if (el.classList.contains('session-rows-gap')) return Number.parseFloat((el as HTMLElement).style.height);
  return [...el.children].reduce((sum, child) => sum + heightOf(child), 0);
}

/** Everything before it among the groups stands over it. */
function boxOf(el: Element): DOMRect {
  if (isColumn(el)) return box(0, sightHeight(el));
  // The page's own box is all of it, and not what the window shows.
  if (el === document.documentElement) return box(-el.scrollTop, contentHeight());
  let top = OVER;
  let at = el;
  while (at.parentElement && !isColumn(at) && !at.classList.contains(ON_PAGE)) {
    for (let over = at.previousElementSibling; over; over = over.previousElementSibling) {
      top += heightOf(over);
    }
    at = at.parentElement;
  }
  return box(top - scrollerOf(at).scrollTop, heightOf(el));
}

/** How much a column shows of the lists in it, or the window of those on the page. */
const sightHeight = (groups: Element): number =>
  isColumn(groups) ? (layout.column ?? layout.window) : layout.window;

const box = (top: number, height: number): DOMRect =>
  ({ top, bottom: top + height, height, left: 0, right: 316, width: 316, x: 0, y: top }) as DOMRect;

/** Where something stands in the window. */
export const topOf = (el: Element): number => boxOf(el).top;

/** The rows the window shows some of, from the upper edge down. */
export const rowsInSight = (): Element[] => shown('.session-item');

/** The holes the window shows, where rows should be. */
export const holesInSight = (): Element[] => shown('.session-rows-gap');

const shown = (what: string): Element[] =>
  [...groupsNow().querySelectorAll(what)].filter((el) => {
    const { top, bottom } = boxOf(el);
    return bottom > 0 && top < sightHeight(groupsNow());
  });

/** How long all of it is together, which is what the scrollbar shows. */
export const contentHeight = (): number => OVER + heightOf(groupsNow());

export const scrollPlace = (): number => scrollerOf(groupsNow()).scrollTop;

/** Puts it so far down and says nothing of it, as a browser does at first with a page it goes back to. */
export function putAt(top: number): void {
  const lowest = contentHeight() - sightHeight(groupsNow());
  scrollerOf(groupsNow()).scrollTop = Math.max(0, Math.min(top, lowest));
}

/** Says that it has scrolled. */
export function sayScrolled(): void {
  const scroller = scrollerOf(groupsNow());
  (scroller === document.documentElement ? document : scroller).dispatchEvent(new Event('scroll'));
}

/** The next frame: what was asked for until now is done, and what the page then is like is seen. */
export function nextFrame(): void {
  const waiting = [...frames.values()];
  frames.clear();
  for (const callback of waiting) callback(performance.now());
  heldAt = scrollPlace();
  whole = shown('.group-head, .session-item')
    .map((line) => ({ line, top: topOf(line) }))
    .filter(({ top }) => top >= 0);
}

/** The reader scrolls so far down. A browser says so in the very frame that shows it. */
export function scrollTo(top: number): void {
  putAt(top);
  act(() => {
    sayScrolled();
    nextFrame();
  });
}

export const scrollToEnd = (): void => scrollTo(Infinity);

/** It goes as far as the first of those lines that is still there, unless the page has scrolled itself. */
function holdOn(): void {
  const anchor = whole.find(({ line }) => line.isConnected);
  if (!anchor || scrollPlace() !== heldAt) return;
  heldAt += topOf(anchor.line) - anchor.top;
  scrollerOf(groupsNow()).scrollTop = heldAt;
}
