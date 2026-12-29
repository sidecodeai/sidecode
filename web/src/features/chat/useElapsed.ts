import { duration } from '../../lib/format';
import { useNow } from '../../lib/useNow';
import { useConnection } from '../../stores/connection';
import { strings } from '../../strings';

/** A time to be read in a sentence, "12s", without the tenth `duration` adds under ten. */
export function wholeSeconds(ms: number): string {
  return ms < 59_500 ? strings.format.seconds(String(Math.round(ms / 1000))) : duration(ms);
}

/**
 * How long something has been going on, counting up; null for its first second.
 * It is counted no further than a connection that was lost: whether it goes on
 * is not known from there.
 */
export function useElapsed(since: number): string | null {
  const now = useNow(1000);
  const lostSince = useConnection((s) => s.lostSince);
  const elapsed = (lostSince ?? now) - since;
  return elapsed < 1000 ? null : wholeSeconds(elapsed);
}
