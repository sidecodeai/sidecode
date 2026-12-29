import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderHook } from '@testing-library/react';
import {
  PRESS_GUARD_MS,
  usePlaceGuard,
  usePressGuard,
  useSendGuard,
} from '../src/features/chat/usePressGuard';

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

const guard = (shown: boolean) =>
  renderHook((props) => usePressGuard(props.shown), { initialProps: { shown } });

describe('usePressGuard', () => {
  it('takes no press for a moment after the button takes another’s place', () => {
    const { result, rerender } = guard(false);
    rerender({ shown: true });
    expect(result.current()).toBe(false);
    vi.advanceTimersByTime(PRESS_GUARD_MS - 1);
    expect(result.current()).toBe(false);
    vi.advanceTimersByTime(1);
    expect(result.current()).toBe(true);
  });

  it('answers at once when the button was there from the start', () => {
    expect(guard(true).result.current()).toBe(true);
  });

  it('counts from the change, not from the last render', () => {
    const { result, rerender } = guard(false);
    rerender({ shown: true });
    vi.advanceTimersByTime(PRESS_GUARD_MS - 100);
    rerender({ shown: true });
    vi.advanceTimersByTime(100);
    expect(result.current()).toBe(true);
  });

  it('guards again every time the button comes back', () => {
    const { result, rerender } = guard(false);
    rerender({ shown: true });
    vi.advanceTimersByTime(PRESS_GUARD_MS);
    rerender({ shown: false });
    rerender({ shown: true });
    expect(result.current()).toBe(false);
  });
});

describe('usePlaceGuard', () => {
  const place = () => renderHook(() => usePlaceGuard()).result.current;

  it('takes the first press, whichever of the two it is', () => {
    expect(place()('microphone')).toBe(true);
    expect(place()('cancel')).toBe(true);
  });

  it('refuses the other meaning right after a press, and takes it a moment later', () => {
    const takes = place();
    takes('microphone');
    vi.advanceTimersByTime(PRESS_GUARD_MS - 1);
    expect(takes('cancel')).toBe(false);
    vi.advanceTimersByTime(1);
    expect(takes('cancel')).toBe(true);
  });

  it('never holds back the same meaning', () => {
    const takes = place();
    takes('microphone');
    expect(takes('microphone')).toBe(true);
  });

  it('counts from the press that was taken, so refused ones do not add up', () => {
    const takes = place();
    takes('microphone');
    for (let pressed = 0; pressed < 6; pressed += 1) {
      vi.advanceTimersByTime(100);
      expect(takes('cancel')).toBe(false);
    }
    vi.advanceTimersByTime(PRESS_GUARD_MS - 600);
    expect(takes('cancel')).toBe(true);
  });
});

describe('useSendGuard', () => {
  const guard = () => renderHook(() => useSendGuard()).result.current;

  it('takes every press while nothing has come into the field by itself', () => {
    const { takesPress } = guard();
    expect(takesPress()).toBe(true);
    expect(takesPress()).toBe(true);
  });

  it('takes none until there has been time to look at what came', () => {
    const { hold, takesPress } = guard();
    hold();
    expect(takesPress()).toBe(false);
    vi.advanceTimersByTime(PRESS_GUARD_MS);
    expect(takesPress()).toBe(true);
  });

  it('counts from the last that came', () => {
    const { hold, takesPress } = guard();
    hold();
    vi.advanceTimersByTime(PRESS_GUARD_MS - 100);
    hold();
    vi.advanceTimersByTime(PRESS_GUARD_MS - 100);
    expect(takesPress()).toBe(false);
  });

  it('takes the next press of someone who was too quick, without another wait', () => {
    const { hold, takesPress } = guard();
    hold();
    vi.advanceTimersByTime(PRESS_GUARD_MS - 100);
    expect(takesPress()).toBe(false);
    vi.advanceTimersByTime(400);
    expect(takesPress()).toBe(true);
  });

  it('takes no press of a burst, however long it goes on, until the key has rested', () => {
    const { hold, takesPress } = guard();
    hold();
    for (let pressed = 0; pressed < 20; pressed += 1) {
      vi.advanceTimersByTime(200);
      expect(takesPress()).toBe(false);
    }
    vi.advanceTimersByTime(400);
    expect(takesPress()).toBe(true);
  });
});
