import { useContext } from 'react';
import type { TimelineItem } from '../../../stores/timeline';
import { mark, OpenedContext, unmark, useOpened } from '../openedSteps';
import { isCut } from './toolCut';

interface StepOpen {
  open: boolean;
  toggle: () => void;
  /** A60: the parts the device left out are on their way. */
  fetching: boolean;
  /** Asks for them, again after a fetch that failed. */
  fetchWhole: () => void;
}

/** Whether a step's details are open, and what opening them takes. */
export function useStepOpen(item: TimelineItem, onOpenFull: (blockId: string) => Promise<void>): StepOpen {
  const store = useContext(OpenedContext);
  const { key } = item;
  const open = useOpened(({ steps }) => steps.has(key));
  const fetching = useOpened((opened) => opened.fetching.has(key));

  const fetchWhole = (): void => {
    mark(store, 'fetching', key);
    // `onOpenFull` reports its own failure, and the step then offers the fetch again.
    void onOpenFull(key).finally(() => unmark(store, 'fetching', [key]));
  };
  const toggle = (): void => {
    if (open) {
      unmark(store, 'steps', [key]);
      return;
    }
    mark(store, 'steps', key);
    mark(store, 'kept', key);
    if (!fetching && lacksParts(item)) fetchWhole();
  };
  return { open, toggle, fetching, fetchWhole };
}

/**
 * Whether opening the step asks the device for the whole of it (A60). A running
 * one is still being written, and its next event replaces whatever a fetch
 * would bring.
 */
const lacksParts = ({ event, full }: TimelineItem): boolean =>
  event.kind === 'tool_call' && event.status !== 'running' && isCut(event) && full !== true;
