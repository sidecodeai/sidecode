/**
 * The header and the dock float over the transcript, and whatever measures its
 * rows takes off the strips they cover (`src/features/chat/overlayInsets.ts`).
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { onClearAreaResize, overlayInsets } from '../src/features/chat/overlayInsets';
import { lowestOnScreen } from '../src/features/chat/useReadingTracker';
import { cover, resized, stubResizeObserver } from './resizes';

const scroller = document.createElement('div');

/** The body of the first rule in one of the chat's stylesheets that opens with this selector. */
const rule = (file: string, selector: string): string => {
  const css = readFileSync(join(process.cwd(), 'src', 'features', 'chat', file), 'utf8');
  return css.slice(css.indexOf(`\n${selector} {`)).split('}')[0] ?? '';
};

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('overlayInsets', () => {
  it('reads the strips off the scroller’s scroll padding', () => {
    cover({ top: 84, bottom: 176.5 });
    expect(overlayInsets(scroller)).toEqual({ top: 84, bottom: 176.5 });
  });

  it('is nothing where nothing is laid out', () => {
    expect(overlayInsets(scroller)).toEqual({ top: 0, bottom: 0 });
  });

  // The two are one value in the stylesheet, so what the page measures by is
  // what the rows are padded with.
  it('is what the rows are padded with', () => {
    const timeline = rule('frame.css', '.timeline');
    expect(timeline).toContain('var(--chat-top)');
    expect(timeline).toContain('var(--chat-bottom)');
    expect(timeline).toMatch(/\n\s*padding: var\(--covered\);/);
    expect(timeline).toMatch(/\n\s*scroll-padding: var\(--covered\);/);
  });
});

// A browser that shows a word it found, or the one a screen reader is at, scrolls whatever it may
// to get there. jsdom lays nothing out, so what it may is read from the stylesheet.
describe('the conversation’s column', () => {
  it('is never what a browser scrolls', () => {
    expect(rule('frame.css', '.chat-main')).toMatch(/\n\s*overflow: clip;\s*$/);
  });

  it.each([
    ['frame.css', '.timeline'],
    ['upNext.css', '.up-next-list'],
  ])('has the words that are only heard scroll with the rows: %s %s', (file, selector) => {
    expect(rule(file, selector)).toMatch(/\n\s*position: relative;/);
    expect(rule(file, selector)).toMatch(/\n\s*overflow-y: auto;/);
  });
});

describe('onClearAreaResize', () => {
  it('hears of every change until it is stopped', () => {
    stubResizeObserver();
    const changed = vi.fn();
    const stop = onClearAreaResize(scroller, changed);
    resized(scroller);
    resized(scroller);
    expect(changed).toHaveBeenCalledTimes(2);

    stop();
    resized(scroller);
    expect(changed).toHaveBeenCalledTimes(2);
  });

  it('does nothing where sizes cannot be watched', () => {
    vi.stubGlobal('ResizeObserver', undefined);
    expect(() => onClearAreaResize(scroller, vi.fn())()).not.toThrow();
  });
});

describe('the lowest row on screen', () => {
  const HEIGHT = 400;

  /** Six rows of 100 px, scrolled to the top of a transcript 400 px high. */
  beforeEach(() => {
    scroller.innerHTML = [1, 2, 3, 4, 5, 6]
      .map((seq) => `<div data-row-seq="${seq}"><p data-at="${(seq - 1) * 100}"></p></div>`)
      .join('');
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function rect(
      this: HTMLElement,
    ) {
      const top = Number(this.dataset.at ?? 0);
      return { top, bottom: this === scroller ? HEIGHT : top + 100 } as DOMRect;
    });
  });

  it('is the last one whose top shows', () => {
    expect(lowestOnScreen(scroller)).toBe(4);
  });

  it('is never one the dock covers', () => {
    cover({ top: 84, bottom: 120 });
    // The fourth row starts at 300, under a dock that starts at 280.
    expect(lowestOnScreen(scroller)).toBe(3);
  });
});
