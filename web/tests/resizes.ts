/**
 * jsdom lays nothing out, so nothing in it ever changes size. A test that is
 * about a size changing says which element did, and whatever watches it hears.
 */
import { act } from '@testing-library/react';
import { vi } from 'vitest';

class DrivenResizeObserver {
  static live = new Set<DrivenResizeObserver>();
  readonly watched = new Set<Element>();

  constructor(readonly callback: ResizeObserverCallback) {
    DrivenResizeObserver.live.add(this);
  }

  observe(target: Element) {
    this.watched.add(target);
  }

  unobserve(target: Element) {
    this.watched.delete(target);
  }

  disconnect() {
    this.watched.clear();
    DrivenResizeObserver.live.delete(this);
  }
}

/** Puts the driven observer in place; `vi.unstubAllGlobals()` takes it away. */
export function stubResizeObserver(): void {
  DrivenResizeObserver.live.clear();
  vi.stubGlobal('ResizeObserver', DrivenResizeObserver);
}

/** Tells everything that watches `target` that its size changed. */
export function resized(target: Element): void {
  act(() => {
    for (const observer of [...DrivenResizeObserver.live]) {
      if (observer.watched.has(target)) observer.callback([], observer);
    }
  });
}

/** What the header and the dock cover of the transcript, as the stylesheet would have it computed. */
export function cover(insets: { top: number; bottom: number }): void {
  const computed = window.getComputedStyle.bind(window);
  vi.spyOn(window, 'getComputedStyle').mockImplementation((element, pseudo) => {
    const style = computed(element, pseudo);
    return new Proxy(style, {
      get: (target, name) => {
        if (name === 'scrollPaddingTop') return `${insets.top}px`;
        if (name === 'scrollPaddingBottom') return `${insets.bottom}px`;
        const value: unknown = Reflect.get(target, name);
        return typeof value === 'function' ? (value.bind(target) as unknown) : value;
      },
    });
  });
}
