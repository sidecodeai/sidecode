import { useEffect, useState } from 'react';
import { useSettings } from '../../../stores/settings';
import type { TimelineItem } from '../../../stores/timeline';
import type { ErrorEvent } from '../../../protocol/types';
import { mayBeLimit } from '../limitStop';
import { useTurn } from '../turnContext';
import { ErrorLine } from './NoticeRow';

/** A device looks up when the limit resets before it ends the turn, for up to 7 s where it asks the agent. */
const LOOKED_UP_MS = 10_000;

/**
 * Something that went wrong, read out as soon as it is there. Only one that may
 * turn out to be the usage limit waits, for as long as its turn does not end:
 * the sentence that takes its place at Simple is read out instead (`LimitWords.tsx`).
 */
export function ErrorRow({ item, event }: { item: TimelineItem; event: ErrorEvent }) {
  const waits = useMayBecomeLimit(item, event);
  // A line that is an alert from the start is read out; one that becomes an alert may not be.
  return <ErrorLine key={waits ? 'waits' : 'alert'} event={event} alert={!waits} />;
}

function useMayBecomeLimit({ seq }: TimelineItem, event: ErrorEvent): boolean {
  const turn = useTurn();
  const simple = useSettings((s) => s.timelineDetail) === 'simple';
  const [late, setLate] = useState(false);
  const waits = simple && !late && mayBeLimit(event) && turn !== null && seq > turn.after;
  useEffect(() => {
    if (!waits) return;
    const timer = window.setTimeout(() => setLate(true), LOOKED_UP_MS);
    return () => window.clearTimeout(timer);
  }, [waits]);
  return waits;
}
