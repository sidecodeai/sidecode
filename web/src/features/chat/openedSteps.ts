/**
 * What the reader opened in one transcript. It is kept by the steps' own keys
 * and apart from the rows, because a row can be drawn anew at any time — steps
 * join it, older history comes in above it, the level of detail changes — and
 * what the reader opened stays open through all of it.
 */
import { createContext, useContext, useState } from 'react';
import { createStore, useStore, type StoreApi } from 'zustand';

export interface Opened {
  /** Steps with their details open. */
  readonly steps: ReadonlySet<string>;
  /** Steps that were open at any time: each keeps its row while it runs (`timelineRows.ts`). */
  readonly kept: ReadonlySet<string>;
  /** Rows of several blocks with the list of them open, each by a block in it. */
  readonly lists: ReadonlySet<string>;
  /** Long runs of steps drawn whole, each by its mark (`foldRows.ts`). */
  readonly runs: ReadonlySet<string>;
  /** Long texts shown to their end, by the step they belong to and what they are of it. */
  readonly texts: ReadonlySet<string>;
  /** Steps whose left-out parts are on their way (A60). */
  readonly fetching: ReadonlySet<string>;
}

export type OpenedStore = StoreApi<Opened>;

const NONE: ReadonlySet<string> = new Set();

export const createOpened = (): OpenedStore =>
  createStore<Opened>()(() => ({
    steps: NONE,
    kept: NONE,
    lists: NONE,
    runs: NONE,
    texts: NONE,
    fetching: NONE,
  }));

/** The transcript's own store; the default is for a card drawn outside one. */
export const OpenedContext = createContext<OpenedStore>(createOpened());

export function useOpened<T>(select: (opened: Opened) => T): T {
  return useStore(useContext(OpenedContext), select);
}

export function mark(store: OpenedStore, shelf: keyof Opened, key: string): void {
  store.setState((opened) => ({ [shelf]: new Set(opened[shelf]).add(key) }));
}

export function unmark(store: OpenedStore, shelf: keyof Opened, keys: readonly string[]): void {
  store.setState((opened) => {
    const left = new Set(opened[shelf]);
    for (const key of keys) left.delete(key);
    return left.size === opened[shelf].size ? opened : { [shelf]: left };
  });
}

/**
 * Whether a long text is shown to its end, and the way to change that. With a
 * name it is remembered for as long as the transcript is on screen, without one
 * for as long as the text is.
 */
export function useShownWhole(name?: string): [whole: boolean, toggle: () => void] {
  const [own, setOwn] = useState(false);
  const store = useContext(OpenedContext);
  const kept = useStore(store, ({ texts }) => name !== undefined && texts.has(name));
  if (name === undefined) return [own, () => setOwn(!own)];
  return [kept, () => (kept ? unmark(store, 'texts', [name]) : mark(store, 'texts', name))];
}
