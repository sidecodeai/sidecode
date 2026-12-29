import { useEffect, useRef } from 'react';
import { Loading } from '../../../components/Loading';

/** Stands where a long text goes on: once it is in sight, the next stretch is read. */
export function TextEnd({ goOn }: { goOn: (signal: AbortSignal) => void }) {
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!end.current) return;
    const left = new AbortController();
    const observer = new IntersectionObserver((sightings) => {
      if (!sightings.some((sighting) => sighting.isIntersecting)) return;
      observer.disconnect();
      goOn(left.signal);
    });
    observer.observe(end.current);
    return () => {
      observer.disconnect();
      left.abort();
    };
  }, [goOn]);

  return (
    <div ref={end}>
      <Loading />
    </div>
  );
}
