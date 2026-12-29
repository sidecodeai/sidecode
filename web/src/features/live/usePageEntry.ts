import { useLayoutEffect } from 'react';
import { useLive } from './store';

/**
 * Says that the page on screen has an entry to the voice assistant, for as long as it draws one: a
 * call that is on shows there. On a page that says nothing it shows in the corner (`CallCorner`),
 * so one without an entry, or one that nobody thought of, still tells that the microphone is open
 * and lets the person close it. Said before the paint, so the call is on show once at every moment.
 */
export function usePageEntry(drawn: boolean): void {
  useLayoutEffect(() => (drawn ? useLive.getState().addEntry() : undefined), [drawn]);
}
