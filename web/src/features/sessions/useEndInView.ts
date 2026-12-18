/**
 * A path is read from its end, so a one-line field that holds one keeps the
 * end in view while it is not being edited: when it is filled in, when its
 * width changes, and when it loses focus, where a browser scrolls a field back
 * to its start. While the field has focus the caret decides what shows, as in
 * any field.
 */
import { useEffect, useLayoutEffect, type RefObject } from 'react';

function showEnd(field: HTMLInputElement): void {
  if (field !== document.activeElement) field.scrollLeft = field.scrollWidth;
}

export function useEndInView(ref: RefObject<HTMLInputElement | null>, value: string): void {
  useLayoutEffect(() => {
    if (ref.current) showEnd(ref.current);
  }, [ref, value]);

  useEffect(() => {
    const field = ref.current;
    if (!field) return;
    const keep = () => showEnd(field);
    // `focusout` comes after `blur`, and so after the browser's own scroll back to the start.
    field.addEventListener('focusout', keep);
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(keep);
    observer?.observe(field);
    return () => {
      field.removeEventListener('focusout', keep);
      observer?.disconnect();
    };
  }, [ref]);
}
