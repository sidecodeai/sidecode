/**
 * A word of the composer's row that has no room for its second part is as wide as
 * its first (`composerWord.css`). The part goes by wrapping out of sight, and a
 * line that has wrapped still takes all the width it was offered, which shows as
 * soon as a pointer is on the word. No stylesheet can ask whether a line has
 * wrapped, so the line is marked here.
 */
import { useLayoutEffect, type RefObject } from 'react';

/** Asks with the second part in its place, so an answer never depends on the last one. */
function markCut(line: HTMLElement): void {
  const [name, rest] = line.querySelectorAll<HTMLElement>(':scope > span');
  line.removeAttribute('data-cut');
  if (name && rest) line.toggleAttribute('data-cut', rest.offsetTop > name.offsetTop);
}

/** Keeps the mark true as the words, what stands beside them and the box change. */
export function useWordFit(lineRef: RefObject<HTMLElement | null>): void {
  // After every render: the composer draws its whole row at once, so whatever
  // takes room from the word, a button that turned up beside it included, is one.
  useLayoutEffect(() => {
    if (lineRef.current) markCut(lineRef.current);
  });

  useLayoutEffect(() => {
    const line = lineRef.current;
    const box = line?.closest('.composer-box');
    if (!line || !box || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => markCut(line));
    observer.observe(box);
    // The name's own size changes when the page's typeface arrives.
    if (line.firstElementChild) observer.observe(line.firstElementChild);
    return () => observer.disconnect();
  }, [lineRef]);
}
