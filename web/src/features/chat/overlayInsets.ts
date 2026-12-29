/**
 * What floats over the transcript covers a strip of it at each end: the header
 * at the top, the dock with the composer at the bottom. The scroller carries
 * the two as its padding and its scroll padding (`frame.css`), so its first and
 * last rows can be scrolled clear of them and a focused control is brought into
 * view between them. Whatever measures rows against the transcript's edges
 * takes the strips off first.
 */
export interface OverlayInsets {
  top: number;
  bottom: number;
}

/** A computed length in pixels; `auto`, or a page with no layout, is none. */
const pixels = (length: string): number => Number.parseFloat(length) || 0;

export function overlayInsets(scroller: Element): OverlayInsets {
  const style = getComputedStyle(scroller);
  return { top: pixels(style.scrollPaddingTop), bottom: pixels(style.scrollPaddingBottom) };
}

/**
 * Calls `changed` once at the start and then whenever the part of the
 * transcript left clear changes size: the dock grows with a line typed or a
 * notice over it, or the window is resized. Both change the scroller's content
 * box, its padding being the strips. The function returned stops it.
 */
export function onClearAreaResize(scroller: Element, changed: () => void): () => void {
  if (typeof ResizeObserver === 'undefined') return () => undefined;
  const observer = new ResizeObserver(() => changed());
  observer.observe(scroller);
  return () => observer.disconnect();
}
