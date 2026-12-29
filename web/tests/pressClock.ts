/**
 * The composer refuses a press that follows too closely on another one in the same
 * place (`usePressGuard.ts`). A test's presses have no time between them, so one
 * that means a second press moves this clock on first.
 */
import { act } from '@testing-library/react';
import { vi } from 'vitest';
import { PRESS_GUARD_MS } from '../src/features/chat/usePressGuard';

/** Holds the clock the guards read; `later` is a person's second, separate press. */
export function pressClock(): { pass: (ms: number) => void; later: () => void } {
  // Whole milliseconds: a fraction can lose the last of the wait when it is added.
  let now = Math.ceil(performance.now());
  vi.spyOn(performance, 'now').mockImplementation(() => now);
  const pass = (ms: number) =>
    act(() => {
      now += ms;
    });
  return { pass, later: () => pass(PRESS_GUARD_MS) };
}
