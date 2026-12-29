import { useEffect, useState } from 'react';
import { stopSentence, type LimitRow } from './limitStop';
import type { Row } from './timelineRows';

/** The device sets the time it goes on at right after the end of the turn: the sentence is whole by then. */
const WHOLE_MS = 1_000;

/** By then it was read out, and nobody is to come upon it a second time. */
const HEARD_MS = 10_000;

interface Props {
  rows: readonly Row[];
  /** The newest event the app holds, `TimelineState.lastSeq`. */
  held: number;
}

/**
 * That the agent has just stopped at the usage limit, for someone who listens:
 * once, in the sentence its row is drawn as. Its place is there before there is
 * anything to say, as that of a lost connection is (`LostWords.tsx`).
 */
export function LimitWords({ rows, held }: Props) {
  // What the conversation opened with is not news.
  const [since] = useState(held);
  const stop = newestStop(rows, since);
  const [told, setTold] = useState({ key: '', words: '' });

  const key = stop?.end.key;
  const words = stop && stopSentence(stop);
  useEffect(() => {
    if (key === undefined || words === undefined || key === told.key) return;
    const timer = window.setTimeout(() => setTold({ key, words }), WHOLE_MS);
    return () => window.clearTimeout(timer);
  }, [key, words, told.key]);

  useEffect(() => {
    if (told.words === '') return;
    const timer = window.setTimeout(() => setTold({ key: told.key, words: '' }), HEARD_MS);
    return () => window.clearTimeout(timer);
  }, [told]);

  return (
    <p className="sr-only" aria-live="assertive">
      {told.words}
    </p>
  );
}

/** The last stop at the limit the app was told of after `since`. */
function newestStop(rows: readonly Row[], since: number): LimitRow | undefined {
  const row = rows.findLast(({ kind }) => kind === 'limit');
  return row?.kind === 'limit' && row.end.seq > since ? row : undefined;
}
