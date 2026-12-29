import { useLayoutEffect, type RefObject } from 'react';

/** Between the transcript's last row and the top of the dock. */
const GAP_PX = 18;

/**
 * The dock floats over the transcript, which therefore has to end above it.
 * What the dock covers, from the bottom of the conversation's column up to the
 * gap over the dock, is written on the column as `--chat-bottom`, which
 * `frame.css` pads the transcript with, and written again whenever the dock
 * changes size.
 */
export function useDockInset(
  dockRef: RefObject<HTMLElement | null>,
  mainRef: RefObject<HTMLElement | null>,
): void {
  useLayoutEffect(() => {
    const dock = dockRef.current;
    const main = mainRef.current;
    if (!dock || !main) return;
    const write = () => {
      const covered = main.getBoundingClientRect().bottom - dock.getBoundingClientRect().top;
      main.style.setProperty('--chat-bottom', `${Math.ceil(covered) + GAP_PX}px`);
    };
    write();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(write);
    observer.observe(dock);
    return () => observer.disconnect();
  }, [dockRef, mainRef]);
}
