import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useReducedMotion } from '../../lib/useReducedMotion';
import { onClearAreaResize, overlayInsets } from './overlayInsets';
import { useWayDown } from './useWayDown';

const BOTTOM_THRESHOLD_PX = 56;
const TOP_TRIGGER_PX = 120;

/** The opening row's top sits this far below the header. */
const ANCHOR_MARGIN_PX = 12;

/**
 * How long an opening is held while the rows above it settle — Markdown
 * arriving, a lazy part measured — unless the reader scrolls first.
 */
export const SETTLE_MS = 2_000;

const UP_KEYS = new Set(['ArrowUp', 'PageUp', 'Home']);

/** Keys that scroll a page, which count as the reader scrolling the transcript. */
const SCROLL_KEYS = new Set([...UP_KEYS, 'ArrowDown', 'PageDown', 'End', ' ']);

/** Where the transcript opens: not decided yet, the tail, or a row to put at the top. */
export type Opening = { kind: 'wait' } | { kind: 'tail' } | { kind: 'row'; key: string };

const TAIL: Opening = { kind: 'tail' };

interface Options {
  /** Changes on every event, streaming and unconfirmed sends included. */
  revision: string | number;
  /**
   * Changes when the same blocks are drawn differently — the timeline's detail
   * level. A redraw is not older history, so it moves no anchor.
   */
  redraw: string | number;
  /** Key of the first drawn row, so a prepended history page can be told from a tail append. */
  firstKey: string | null;
  /** What the line over the rows says, or nothing: it comes and goes while an older page is read. */
  over?: string | null;
  onReachTop: () => void;
  /** Where the transcript opens; the tail when nothing says otherwise. */
  opening?: Opening;
}

/** The first box drawn for a row: the row's own element, its wrapper having none. */
function rowBox(scroller: HTMLElement, key: string): Element | null {
  for (const row of scroller.querySelectorAll<HTMLElement>('[data-row-key]')) {
    if (row.dataset.rowKey === key) return row.firstElementChild;
  }
  return null;
}

/** Whether the end is in view, or so near that the reader counts as being at it. */
const isAtEnd = (scroller: HTMLElement): boolean =>
  scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= BOTTOM_THRESHOLD_PX;

/** How tall the rows are together, without the strips the header and the dock cover. */
function rowsHeight(scroller: HTMLElement): number {
  const { top, bottom } = overlayInsets(scroller);
  return scroller.scrollHeight - top - bottom;
}

/**
 * Whether a key scrolls the transcript: a scrolling key pressed on the page or
 * in the transcript, not in a field or on a control that takes the key itself.
 */
function scrollsPage(event: KeyboardEvent, scroller: HTMLElement): boolean {
  if (!SCROLL_KEYS.has(event.key)) return false;
  const target = event.target;
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target.closest('input, textarea, select, button')) return false;
  return target === document.body || scroller.contains(target);
}

/**
 * Keeps the timeline pinned to the bottom while the user has not scrolled away,
 * and preserves the scroll anchor when an older history page is prepended. What
 * it follows is the height of what is drawn, whatever changed it, except what
 * the reader opened: whoever opens something is left with it.
 *
 * It also opens the transcript where `docs/DESIGN.md` § "Reading position"
 * says: the opening row's top just under the header, less a small margin, or
 * the tail when the rows from it to the end fit. The opening is placed once it
 * is decided and placed again as the rows settle, until the reader scrolls,
 * touches the transcript or jumps to the latest, or `SETTLE_MS` after it was
 * first placed. Older history is paged in from the top only once the reader has
 * scrolled themselves.
 */
export function useScrollFollow({
  revision,
  redraw,
  firstKey,
  over = null,
  onReachTop,
  opening = TAIL,
}: Options) {
  const ref = useRef<HTMLDivElement>(null);
  const [following, setFollowing] = useState(true);
  // The opening is over — the reader took over, or the rows settled.
  const [settled, setSettled] = useState(false);
  const previousHeight = useRef(0);
  const previousTop = useRef(0);
  const previousFirstKey = useRef(firstKey);
  const previousOver = useRef(over);
  const previousRedraw = useRef(redraw);
  // Written only from event handlers and effects, never during render.
  const followingRef = useRef(true);
  const settledRef = useRef(false);
  const settleTimer = useRef<number | null>(null);
  const readerScrolled = useRef(false);
  const { goingDown, landing, goDown, stopWayDown, endWayDown } = useWayDown(ref);

  /** Keeps where the reader is now, and whether that is the end. */
  const follow = useCallback((el: HTMLElement, atEnd: boolean) => {
    previousTop.current = el.scrollTop;
    followingRef.current = atEnd;
    setFollowing(atEnd);
  }, []);

  /** The opening is over: the reader took over, or the rows are at rest. */
  const settle = useCallback(() => {
    if (settledRef.current) return;
    settledRef.current = true;
    setSettled(true);
    if (settleTimer.current !== null) window.clearTimeout(settleTimer.current);
    settleTimer.current = null;
  }, []);

  const scrollToBottom = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    endWayDown();
    el.scrollTo({ top: el.scrollHeight, behavior: 'auto' });
    follow(el, true);
  }, [endWayDown, follow]);

  const reducedMotion = useReducedMotion();
  /** The jump-to-latest control: the reader's own choice, so the opening is over. */
  const jumpToLatest = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    settle();
    // Nothing is followed on the way down: that would cut it short.
    if (reducedMotion || isAtEnd(el)) scrollToBottom();
    else goDown();
  }, [reducedMotion, settle, scrollToBottom, goDown]);

  const onScroll = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    // The way down leads to where the end was, and what came since lies under it.
    if (landing.current !== null && el.scrollTop >= landing.current - 1) {
      scrollToBottom();
      return;
    }
    // The event of a pin comes with the next frame, when there may be more under
    // it already: whoever was at the end has left it only by going up.
    const stays = followingRef.current && el.scrollTop >= previousTop.current;
    follow(el, stays || isAtEnd(el));
    // An opening placed near the top is not the reader asking for more, and nor
    // is setting out from there for the end.
    if (el.scrollTop <= TOP_TRIGGER_PX && readerScrolled.current && landing.current === null) onReachTop();
  }, [follow, landing, scrollToBottom, onReachTop]);

  /**
   * What the reader opens or closes moves the end without a scroll, so whether
   * they are still at it is read off the rows then.
   */
  const readPlace = useCallback(() => {
    const el = ref.current;
    if (el) follow(el, isAtEnd(el));
  }, [follow]);

  /**
   * Puts the row's top just under the header, less the margin, or as close as
   * the end allows: a row with the rest of the transcript fitting under it
   * leaves the transcript at the bottom, following as before. So does one that
   * all but fits. That near the end counts as being there, so the lines left
   * under it would be hidden with nothing to say so.
   */
  const place = useCallback(
    (key: string): boolean => {
      const el = ref.current;
      const box = el ? rowBox(el, key) : null;
      if (!el || !box) return false;
      const top = box.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop;
      const clear = overlayInsets(el).top + ANCHOR_MARGIN_PX;
      const end = Math.max(0, el.scrollHeight - el.clientHeight);
      const start = Math.max(0, Math.round(top - clear));
      const atEnd = end - start <= BOTTOM_THRESHOLD_PX;
      const target = atEnd ? end : start;
      if (Math.abs(el.scrollTop - target) >= 1) el.scrollTop = target;
      follow(el, atEnd);
      return true;
    },
    [follow],
  );

  const openingRef = useRef(opening);

  /** Places the opening while it is held; its first placement starts the settle window. */
  const applyOpening = useCallback(() => {
    if (settledRef.current) return;
    const current = openingRef.current;
    let placed = false;
    if (current.kind === 'tail') {
      scrollToBottom();
      placed = true;
    } else if (current.kind === 'row') {
      placed = place(current.key);
    }
    if (!placed || settleTimer.current !== null) return;
    settleTimer.current = window.setTimeout(settle, SETTLE_MS);
  }, [place, scrollToBottom, settle]);

  // Only a prepended history page moves the anchor, and the line over the rows, which
  // is there while one is read: somebody who walks through what they sent has it read
  // from anywhere in the transcript. Whoever is at the very top came to see that line.
  // Content appended below the viewport must not drag the reader down, and neither
  // must a redraw: the rows around the reader changed because the reader asked for it.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const redrawn = redraw !== previousRedraw.current;
    const prepended = firstKey !== null && firstKey !== previousFirstKey.current;
    const relined = over !== previousOver.current && previousTop.current > 0;
    if ((prepended || relined) && !redrawn && !followingRef.current) {
      const delta = rowsHeight(el) - previousHeight.current;
      // From where the reader was: a browser that anchors the scroll itself has
      // held the rows on screen by now, unless the reader was at the very top.
      if (prepended ? delta > 0 : delta !== 0) {
        el.scrollTop = previousTop.current + delta;
        // Which stops a browser that was taking the reader down.
        if (landing.current !== null) goDown();
      }
    }
    previousRedraw.current = redraw;
    previousFirstKey.current = firstKey;
    previousOver.current = over;
    previousHeight.current = rowsHeight(el);
    previousTop.current = el.scrollTop;
  }, [firstKey, over, revision, redraw, landing, goDown]);

  // The opening, placed once it is decided and again with every change
  // to the rows while it is held. The caller keeps `opening` the same object
  // while it says the same thing.
  useLayoutEffect(() => {
    openingRef.current = opening;
    applyOpening();
  }, [opening, revision, redraw, applyOpening]);

  /**
   * The transcript is taller or shorter, or less of it is clear: an opening
   * still held is placed again, and a reader at the tail stays there with the
   * last row clear of the dock. Anyone else's rows stay where they are.
   */
  const holdPlace = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    applyOpening();
    if (followingRef.current) scrollToBottom();
    previousHeight.current = rowsHeight(el);
  }, [applyOpening, scrollToBottom]);

  // What is drawn changes height with no event as well: a step has a row only
  // while its computer is offline, the line at the end says more, the Markdown
  // renderer arrives, a card is folded once it was measured.
  useEffect(() => {
    const rows = ref.current?.firstElementChild;
    if (!rows || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(holdPlace);
    observer.observe(rows);
    return () => observer.disconnect();
  }, [holdPlace]);

  // The dock grew over the transcript, or the window changed.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    return onClearAreaResize(el, holdPlace);
  }, [holdPlace]);

  // The reader's own hand ends the opening. Scrolling it — a wheel, a
  // swipe, the keys, the scroll bar — also lets older history page in at the
  // top, and stops the way down unless it leads there too. A touch or a click on
  // a row only stops the opening from moving: the second click of a double one
  // lands on the rows, the control being gone by then.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const scrolled = (onward: boolean) => {
      readerScrolled.current = true;
      settle();
      if (!onward) stopWayDown();
    };
    const onWheel = (event: WheelEvent) => scrolled(event.deltaY >= 0);
    const onDrag = () => scrolled(false);
    const onKey = (event: KeyboardEvent) => {
      if (scrollsPage(event, el)) scrolled(!UP_KEYS.has(event.key));
    };
    const onPointer = (event: PointerEvent) => {
      if (event.target === el) scrolled(false);
      else settle();
    };
    // A frame's callbacks run before its heights are reported, so whoever opened
    // something is known to have left the end before the new height is followed.
    const onClick = () => {
      settle();
      requestAnimationFrame(readPlace);
    };
    el.addEventListener('wheel', onWheel, { passive: true });
    el.addEventListener('touchmove', onDrag, { passive: true });
    el.addEventListener('touchstart', settle, { passive: true });
    el.addEventListener('pointerdown', onPointer);
    el.addEventListener('click', onClick);
    document.addEventListener('keydown', onKey);
    return () => {
      el.removeEventListener('wheel', onWheel);
      el.removeEventListener('touchmove', onDrag);
      el.removeEventListener('touchstart', settle);
      el.removeEventListener('pointerdown', onPointer);
      el.removeEventListener('click', onClick);
      document.removeEventListener('keydown', onKey);
    };
  }, [settle, stopWayDown, readPlace]);

  useEffect(
    () => () => {
      if (settleTimer.current !== null) window.clearTimeout(settleTimer.current);
    },
    [],
  );

  // An event is followed at once, and not with the next frame, which is when its
  // height is reported: a tab out of sight draws none, and the reading position
  // is measured in it when it is closed.
  useEffect(() => {
    if (followingRef.current) scrollToBottom();
  }, [revision, redraw, scrollToBottom]);

  return { ref, following, goingDown, settled, jumpToLatest, onScroll, readPlace };
}
