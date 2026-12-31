import { useCallback, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { visibleWindow } from '../../components/popoverPlacement';
import { drawnRows, isPage, scrollerOf, sightOf } from './listSight';
import { placesNear, ROW_PX, rowHeight, rowsAtTop, WHOLE, withGaps, type RowToDraw } from './rowsInSight';

/** What the last look at the page made of a long list. */
interface Look {
  /** The keys of the rows that are drawn, beside the first and the last. */
  drawn: ReadonlySet<string>;
  height: number;
}

const NO_LOOK: Look = { drawn: new Set(), height: ROW_PX };

interface RowsInSight {
  list: RefObject<HTMLUListElement | null>;
  /** Whether the list is too long to have all of its rows. */
  long: boolean;
  rows: readonly RowToDraw[];
}

/**
 * The rows that a list of these keys draws (`rowsInSight.ts`), by a look at where it stands. There is
 * one whenever something scrolls or changes size, the keyboard comes to a row, or the keys are another
 * array, as they are whenever this list or one around it has changed (`selectSessionLayout`). A row
 * goes only by a look: an update by itself takes none away. One with the focus, or with a menu or a
 * dialog of its own (`data-held`), stays wherever the list is scrolled.
 */
export function useRowsInSight(keys: readonly string[]): RowsInSight {
  const list = useRef<HTMLUListElement>(null);
  // What has the focus in it, or had it last: a dialog opened from a row hands the focus back there.
  const focused = useRef<Element | null>(null);
  const long = keys.length > WHOLE;
  const [looked, setLooked] = useState(NO_LOOK);

  // A list that grows long has had all of its rows until now, and keeps them until the next look.
  const [had, setHad] = useState(keys);
  if (had !== keys) {
    setHad(keys);
    if (long && had.length <= WHOLE) setLooked({ ...looked, drawn: new Set(had) });
  }

  const look = useCallback((): void => {
    if (!long || !list.current) return;
    if (list.current.contains(document.activeElement)) focused.current = document.activeElement;
    const next = lookAt(list.current, keys, focused.current);
    setLooked((last) => (isSame(last, next) ? last : next));
  }, [keys, long]);

  useLayoutEffect(look, [look]);
  useLayoutEffect(() => {
    if (!long || !list.current) return;
    return watch(list.current, look);
  }, [look, long]);

  const placeOf = useMemo(() => new Map(keys.map((key, place) => [key, place])), [keys]);
  const rows = useMemo(() => {
    if (!long) return withGaps([...keys.keys()], 0);
    // From above and from below the keyboard comes to the first and the last.
    const drawn = [...looked.drawn].flatMap((key) => placeOf.get(key) ?? []);
    const places = new Set([0, ...drawn, keys.length - 1]);
    return withGaps([...places].sort((a, b) => a - b), looked.height);
  }, [keys, placeOf, long, looked]);

  return { list, long, rows };
}

function lookAt(list: HTMLElement, keys: readonly string[], focused: Element | null): Look {
  const rows = drawnRows(list);
  const height = rowHeight(rows);
  const [from, to] =
    height > 0
      ? placesNear(rows, sightOf(list))
      : placesNear(rowsAtTop(keys.length), { top: 0, bottom: visibleWindow().height });
  // The rows beside one that is held are where Tab and Shift+Tab go from it.
  const held = rows
    .filter(({ row }) => row.contains(focused) || row.hasAttribute('data-held'))
    .flatMap(({ place }) => keys.slice(Math.max(0, place - 1), place + 2));
  return { drawn: new Set([...keys.slice(from, to), ...held]), height: height || ROW_PX };
}

const isSame = (a: Look, b: Look): boolean =>
  Math.abs(a.height - b.height) < 0.01 &&
  a.drawn.size === b.drawn.size &&
  [...a.drawn].every((key) => b.drawn.has(key));

/** Looks again whenever other rows may be in sight, or the keyboard is at another, until told to stop. */
function watch(list: HTMLElement, look: () => void): () => void {
  const scroller = scrollerOf(list);
  const scrolled = isPage(scroller) ? document : scroller;
  // Within the frame that shows the new place, which would have a hole in it otherwise. Chrome tells a
  // frame late that it has put a page back where it stood; the observer, new with the page, is in time.
  const lookNow = (): void => flushSync(look);
  // An animation frame asked for in a scroll event is still the frame that the event is in. The look waits
  // for it: once a page was laid out inside a scroll event, Safari 27.0 no longer holds any of it in place.
  let frame = 0;
  const onScroll = (): void => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(lookNow);
  };
  scrolled.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', look);
  list.addEventListener('focusin', look);
  const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(lookNow);
  observer?.observe(list);
  return () => {
    cancelAnimationFrame(frame);
    scrolled.removeEventListener('scroll', onScroll);
    window.removeEventListener('resize', look);
    list.removeEventListener('focusin', look);
    observer?.disconnect();
  };
}
