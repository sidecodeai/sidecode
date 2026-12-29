import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';

/**
 * Gives focus back to where a panel came from when the panel goes with focus still inside it,
 * whatever takes it away: Escape, its own button, or another panel in its place. Focus that is
 * already elsewhere stays there.
 */
export function useFocusReturn(panel: RefObject<HTMLElement | null>, giveBack: () => void): void {
  const latest = useRef(giveBack);
  useEffect(() => {
    latest.current = giveBack;
  });

  // A layout effect is undone while the panel is still in the document, which is the last moment
  // that says where focus is.
  useLayoutEffect(() => {
    const el = panel.current;
    return () => {
      if (el?.contains(document.activeElement)) latest.current();
    };
  }, [panel]);
}
