import { useLayoutEffect, useState, type RefObject } from 'react';

/**
 * How many lines the text takes at the width it has, however few it was written in, and with the
 * words in `held` kept whole: a folded one is no higher for that, so no observer would tell.
 */
export function useDrawnLines(ref: RefObject<HTMLElement | null>, text: string, held: ReadonlySet<number>): number {
  const [lines, setLines] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const measure = (): void => {
      const height = parseFloat(getComputedStyle(element).lineHeight);
      setLines(height > 0 ? Math.round(element.scrollHeight / height) : 0);
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref, text, held]);
  return lines;
}
