import { useSyncExternalStore } from 'react';

/** A phone's width, where the field always has a row of its own. */
const QUERY = '(max-width: 640px)';

function subscribe(changed: () => void): () => void {
  const list = window.matchMedia?.(QUERY);
  list?.addEventListener('change', changed);
  return () => list?.removeEventListener('change', changed);
}

const isNarrow = (): boolean => window.matchMedia?.(QUERY).matches ?? false;

export function useNarrow(): boolean {
  return useSyncExternalStore(subscribe, isNarrow);
}
