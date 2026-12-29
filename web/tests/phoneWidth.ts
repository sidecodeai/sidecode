import { vi } from 'vitest';

/** The window is a phone's until globals are unstubbed: jsdom has no `matchMedia`, and lays nothing out. */
export function phoneWidth(): void {
  vi.stubGlobal('matchMedia', (media: string) => ({
    media,
    matches: media === '(max-width: 640px)',
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}
