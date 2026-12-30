import { useEffect, useRef, useState } from 'react';
import { strings } from '../../strings';
import { HistoryNotice } from './HistoryNotice';
import { inputsAtHand, readOlderInputs } from './olderInputs';

/**
 * Stands at the end of the earlier messages where there may be older ones, which are read once it is in
 * sight. It goes on for as long as it is, since pages that hold no input push it nowhere.
 */
export function EarlierEnd({ sessionKey }: { sessionKey: string }) {
  const end = useRef<HTMLParagraphElement>(null);
  const [searches, setSearches] = useState(0);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!end.current) return;
    let isGone = false;
    const observer = new IntersectionObserver((sightings) => {
      if (!sightings.some((sighting) => sighting.isIntersecting)) return;
      observer.disconnect();
      const known = inputsAtHand(sessionKey).length;
      void readOlderInputs(sessionKey, () => inputsAtHand(sessionKey).length > known).then((isRead) => {
        if (isGone) return;
        setFailed(!isRead);
        setSearches((times) => times + 1);
      });
    });
    observer.observe(end.current);
    return () => {
      isGone = true;
      observer.disconnect();
    };
  }, [sessionKey, searches, failed]);

  if (failed) {
    return <HistoryNotice message={strings.compose.earlierFailed} onRetry={() => setFailed(false)} />;
  }
  return (
    <p className="past-inputs-end" role="status" ref={end}>
      {strings.compose.earlierLoading}
    </p>
  );
}
