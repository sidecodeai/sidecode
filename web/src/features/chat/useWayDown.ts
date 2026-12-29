/**
 * The smooth way down to the end of the transcript, which "Back to latest" sets
 * out on (`docs/DESIGN.md` § "Reading position"). The browser moves the list;
 * what is kept here is where that leads, and whether it is still going on.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

/** Longer than any browser takes: a list not there by then was led elsewhere. */
export const WAY_DOWN_MS = 2_000;

export function useWayDown(ref: RefObject<HTMLElement | null>) {
  const [goingDown, setGoingDown] = useState(false);
  // The end as it was on setting out, or null while the list is not going there.
  const landing = useRef<number | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const endWayDown = useCallback(() => {
    landing.current = null;
    setGoingDown(false);
  }, []);

  /** Sets out for the end, and once more when something moved the list on the way. */
  const goDown = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    landing.current = el.scrollHeight - el.clientHeight;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(endWayDown, WAY_DOWN_MS);
    setGoingDown(true);
  }, [ref, endWayDown]);

  /**
   * Leaves the list to the reader, who took hold of it. The browser has to be
   * told: Chromium carries on to the end whatever a hand does. It is sent a
   * pixel away, because Firefox makes nothing of being sent to where it is.
   */
  const stopWayDown = useCallback(() => {
    const el = ref.current;
    if (!el || landing.current === null) return;
    endWayDown();
    el.scrollTo({ top: el.scrollTop - 1, behavior: 'auto' });
  }, [ref, endWayDown]);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  return { goingDown, landing, goDown, stopWayDown, endWayDown };
}
