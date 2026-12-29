/** A connection that is back sooner than this was never worth a word. */
export const LOST_AFTER_MS = 3_000;

/** The wait is counted piece by piece, so that a piece can be found not to count. */
const PIECE_MS = 1_000;

/**
 * Follows a connection for as long as it is away, and tells since when it counts
 * as lost, or null while it does not. Counted is time in which somebody could be
 * looking, in one stretch: a page that slept or stood behind another finds every
 * timer due at once when it is back, and mostly its connection a moment later.
 * To say then that it was lost would only make a flash of it.
 */
export function watchAway(tell: (lostSince: number | null) => void): () => void {
  let timer: ReturnType<typeof setTimeout>;
  const count = (seen: number) => {
    const from = Date.now();
    timer = setTimeout(() => {
      const now = Date.now();
      const slept = now - from >= 2 * PIECE_MS;
      const total = slept || document.visibilityState === 'hidden' ? 0 : seen + PIECE_MS;
      if (total === 0) tell(null);
      if (total === LOST_AFTER_MS) tell(now);
      count(total);
    }, PIECE_MS);
  };
  count(0);
  return () => clearTimeout(timer);
}
