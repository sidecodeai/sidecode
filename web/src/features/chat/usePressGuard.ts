import { useCallback, useLayoutEffect, useRef } from 'react';

/** How long a press may still belong to the one before it. */
export const PRESS_GUARD_MS = 700;

/**
 * Presses closer together than this are one burst, as of a key that is hammered. Someone whose
 * press did nothing and who presses again takes longer.
 */
const BURST_MS = PRESS_GUARD_MS / 2;

/**
 * Sending empties the field, and the button that sent becomes Stop under the same
 * finger. The second half of a double click, or of a key pressed twice, must not
 * stop the turn the first half started, so the returned check says no for a moment
 * after the button has taken another's place. A button that was there from the
 * start has replaced nothing and answers at once.
 */
export function usePressGuard(shown: boolean): () => boolean {
  const was = useRef(shown);
  const since = useRef(Number.NEGATIVE_INFINITY);

  useLayoutEffect(() => {
    if (shown && !was.current) since.current = performance.now();
    was.current = shown;
  }, [shown]);

  return useCallback(() => performance.now() - since.current >= PRESS_GUARD_MS, []);
}

/**
 * The same for two buttons that keep taking each other's place, the microphone and
 * Cancel. The wait runs from the press itself: only a press that follows one with
 * the other meaning is refused, so a button that was waited for answers at once.
 */
export function usePlaceGuard(): (meaning: string) => boolean {
  const last = useRef<{ meaning: string; at: number } | null>(null);

  return useCallback((meaning) => {
    const before = last.current;
    const now = performance.now();
    if (before && before.meaning !== meaning && now - before.at < PRESS_GUARD_MS) return false;
    last.current = { meaning, at: now };
    return true;
  }, []);
}

/**
 * Done, the spinner after it and Send are one button, and Enter is Send. What they would send can come
 * into the field by itself: the words of a dictation, the model's version of them, a draft that had
 * been set aside. Nobody has read it then, and the press that follows at once was meant for Done, so
 * whoever puts it there holds Send for a moment. A press that waited for a look at it never notices. A
 * burst that began before does not get through by going on: it is refused until it rests.
 */
export function useSendGuard(): { hold: () => void; takesPress: () => boolean } {
  const until = useRef(Number.NEGATIVE_INFINITY);

  const hold = useCallback(() => {
    until.current = performance.now() + PRESS_GUARD_MS;
  }, []);

  const takesPress = useCallback(() => {
    const now = performance.now();
    if (now >= until.current) return true;
    until.current = Math.max(until.current, now + BURST_MS);
    return false;
  }, []);

  return { hold, takesPress };
}
