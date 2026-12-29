import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';
import { isOutOfWindow, placementFor, visibleWindow, type Align, type Side } from './popoverPlacement';
import { usePagePress } from './usePagePress';

interface Options {
  /** The button the panel belongs to. */
  anchor: RefObject<HTMLElement | null>;
  side: Side;
  align: Align;
  /** Closes the panel, with focus back on the button or left where a press put it. */
  onClose: (returnFocus: boolean) => void;
}

/** What a panel keeps clear to the window's edge, as its placement does. */
const EDGE = 8;

/**
 * A panel on the body beside the button that opened it: placed before the
 * browser paints and again on a scroll under it, no taller than the window
 * leaves it, and closed by Escape, by a press outside it and by a scroll that
 * takes the button out of the window. So it is by a resize, which may take the
 * button away (the chat sidebar is not drawn below 1024 px), and by the window
 * losing focus, as a context menu closes for both.
 */
export function useAnchoredPanel({
  anchor,
  side,
  align,
  onClose,
}: Options): RefObject<HTMLDivElement | null> {
  const panel = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const place = (): void => {
      const button = anchor.current;
      const el = panel.current;
      if (!button || !el) return;
      const visible = visibleWindow();
      const at = placementFor(
        button.getBoundingClientRect(),
        el.getBoundingClientRect(),
        visible,
        align,
        side,
      );
      el.style.left = `${at.left}px`;
      el.style.top = at.top === null ? '' : `${at.top}px`;
      el.style.bottom = at.bottom === null ? '' : `${at.bottom}px`;
      el.style.maxHeight = `${visible.height - (at.top ?? at.bottom ?? 0) - EDGE}px`;
    };
    const follow = (): void => {
      if (isOutOfWindow(anchor.current)) onClose(true);
      else place();
    };

    place();
    window.addEventListener('scroll', follow, true);
    return () => window.removeEventListener('scroll', follow, true);
  }, [anchor, align, side, onClose]);

  usePagePress(true, ({ target }) => {
    // The button's own press is its click's: that closes the panel.
    if (panel.current?.contains(target as Node) || anchor.current?.contains(target as Node)) return;
    onClose(false);
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      onClose(true);
    };
    // Focus goes back to the button, which takes none where it is no longer drawn.
    const onAway = (): void => onClose(true);
    document.addEventListener('keydown', onKey);
    window.addEventListener('resize', onAway);
    window.addEventListener('blur', onAway);
    return () => {
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('resize', onAway);
      window.removeEventListener('blur', onAway);
    };
  }, [onClose]);

  return panel;
}
