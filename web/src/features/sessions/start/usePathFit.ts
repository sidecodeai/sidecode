import { useEffect, useLayoutEffect, type RefObject } from 'react';
import { pathForms } from './pathForms';

/**
 * Writes the longest form of `path` that `word` has room for (`pathForms`). The
 * styles give the word what the rest of the sentence leaves, so a form too long
 * for that overflows it.
 *
 * Where even the shortest one does, the sentence is marked `data-tight` and goes
 * on two lines, the path on the second. Only a path too long for that is cut.
 */
function fitPath(sentence: HTMLElement | null, word: HTMLElement | null, path: string): void {
  if (sentence === null || word === null) return;
  const forms = pathForms(path);
  const fits = (form: string): boolean => {
    word.textContent = form;
    return word.scrollWidth <= word.clientWidth;
  };
  delete sentence.dataset.tight;
  if (forms.some(fits)) return;
  sentence.dataset.tight = '';
  forms.some(fits);
}

/** Keeps `path` written in `word`, an element left empty for it, as whole as `line` has room for. */
export function usePathFit(
  line: RefObject<HTMLElement | null>,
  word: RefObject<HTMLElement | null>,
  path: string,
): void {
  // After every render: the words beside the path may have changed with it.
  useLayoutEffect(() => fitPath(line.current, word.current, path));

  // And when the room changes without one: the window, the sidebar, a font that
  // has arrived. A frame later, because resizing what is observed inside the
  // observer's own callback is a resize loop.
  useEffect(() => {
    const sentence = line.current;
    if (sentence === null || typeof ResizeObserver === 'undefined') return;
    let frame = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => fitPath(sentence, word.current, path));
    });
    for (const part of [sentence, ...sentence.children]) observer.observe(part);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [line, word, path]);
}
