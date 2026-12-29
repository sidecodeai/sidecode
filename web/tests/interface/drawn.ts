/** What the app draws, read off the page. */
import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { vi } from 'vitest';
import { inBoth, plainSpaces, type InBoth, type Words } from './bothLanguages';

/** An answer that turns on the clock, given at that moment. */
export function atTime<T>(now: number, answer: () => T): T {
  vi.setSystemTime(now);
  try {
    return answer();
  } finally {
    vi.useRealTimers();
  }
}

/** What `read` finds on the page the element makes, in each language. */
export const onPage = <T>(element: ReactElement, read: (page: Element) => T): InBoth<T> =>
  inBoth(() => {
    const { container, unmount } = render(element);
    const found = read(container);
    unmount();
    return found;
  });

/** The words of an element that is one quiet line (`components/HintRow.tsx`). */
export const lineOf = (element: ReactElement): Words =>
  onPage(element, (page) => plainSpaces(page.querySelector('.hint-words')?.textContent ?? ''));
