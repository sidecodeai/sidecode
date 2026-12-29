/**
 * A request that is settled closes into a line, and the next card comes up under the finger that
 * has just decided. The second half of a double click, or a second press because the device takes
 * its time, would then decide on something nobody has read. So for a moment after a card closes no
 * card takes a press. Until it closes nothing has moved, and two cards that are both in sight can
 * be decided on one right after the other.
 */
import { useLayoutEffect, useRef } from 'react';
import { PRESS_GUARD_MS } from '../usePressGuard';

/** When the last card closed. The cards share it, for the one that closes is not the one that is pressed next. */
let closedAt = Number.NEGATIVE_INFINITY;

/** Notes when the card closes. One that was settled before it was drawn has moved nothing. */
export function useClosing(isSettled: boolean): void {
  const was = useRef(isSettled);
  useLayoutEffect(() => {
    if (isSettled && !was.current) closedAt = performance.now();
    was.current = isSettled;
  }, [isSettled]);
}

/** Whether a card takes a press now. */
export const takesPress = (): boolean => performance.now() - closedAt >= PRESS_GUARD_MS;

export function forgetClosing(): void {
  closedAt = Number.NEGATIVE_INFINITY;
}
