import { useCallback, useState } from 'react';
import type { LiveEntryState } from '../../live/useLiveEntry';

/** What the capsule opens: the agent's list, the task board, its sub-agents, or the session's menu. */
export type View = 'todos' | 'board' | 'subagents' | 'menu';

export interface HeaderView {
  view: View | null;
  show: (view: View) => void;
  /** A press on what opens a view, which also closes it. */
  press: (view: View) => void;
  shut: () => void;
}

/**
 * Which panel is open under the capsule: one at a time, and none while the voice assistant's is,
 * which can come up by itself. One whose subject goes away, a list the agent dropped or a board
 * the gateway stopped keeping, goes with it.
 */
export function useHeaderView(live: LiveEntryState, there: Record<View, boolean>): HeaderView {
  const [view, setView] = useState<View | null>(null);
  if (view !== null && (live.open || !there[view])) setView(null);

  const { close } = live;
  const show = useCallback(
    (next: View) => {
      close();
      setView(next);
    },
    [close],
  );
  const shut = useCallback(() => setView(null), []);
  return { view, show, press: (next) => (view === next ? shut() : show(next)), shut };
}
