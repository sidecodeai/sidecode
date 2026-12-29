/**
 * The dock floats over the transcript (`src/features/chat/useDockInset.ts`), so
 * the column says how much of it the dock covers, and says it again whenever
 * the dock changes height: a line typed, a notice over the composer.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { useRef } from 'react';
import { render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useDockInset } from '../src/features/chat/useDockInset';
import { resized, stubResizeObserver } from './resizes';

const COLUMN_BOTTOM = 900;
/** Where the dock starts: 16 px over the foot of the column, and as tall as it is. */
let dockTop = 836;

/** How tall one of the page's lower fades is, by the rule that says so. */
const fadeHeight = (sheet: string, selector: string): number => {
  const css = readFileSync(join(process.cwd(), 'src', 'features', 'chat', sheet), 'utf8');
  const [, rule = ''] = css.split(`\n${selector} {`);
  return Number(/--fade-h: (\d+)px;/.exec(rule.slice(0, rule.indexOf('}')))?.[1]);
};

function Harness() {
  const main = useRef<HTMLDivElement>(null);
  const dock = useRef<HTMLDivElement>(null);
  useDockInset(dock, main);
  return (
    <div data-testid="main" ref={main}>
      <div data-testid="dock" ref={dock} />
    </div>
  );
}

beforeEach(() => {
  dockTop = 836;
  stubResizeObserver();
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function rect(
    this: HTMLElement,
  ) {
    const dock = this.dataset.testid === 'dock';
    return { top: dock ? dockTop : 0, bottom: dock ? COLUMN_BOTTOM - 16 : COLUMN_BOTTOM } as DOMRect;
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('useDockInset', () => {
  const inset = (main: HTMLElement) => main.style.getPropertyValue('--chat-bottom');

  it('writes the dock, its margin to the window and a gap over it before the first paint', () => {
    const view = render(<Harness />);
    expect(inset(view.getByTestId('main'))).toBe('82px');
  });

  it('writes it again as the dock grows and shrinks', () => {
    const view = render(<Harness />);
    const dock = view.getByTestId('dock');

    // Two more lines in the field.
    dockTop = 786;
    resized(dock);
    expect(inset(view.getByTestId('main'))).toBe('132px');

    dockTop = 836;
    resized(dock);
    expect(inset(view.getByTestId('main'))).toBe('82px');
  });

  it('rounds up, so that no part of the last row lies under the dock', () => {
    dockTop = 835.6;
    const view = render(<Harness />);
    expect(inset(view.getByTestId('main'))).toBe('83px');
  });

  it('works where sizes cannot be watched, with the size it started from', () => {
    vi.stubGlobal('ResizeObserver', undefined);
    const view = render(<Harness />);
    expect(inset(view.getByTestId('main'))).toBe('82px');
  });

  // The ring on that line and those of the list are drawn as one rectangle in a frame that has both, and whatever
  // glass touches it is blurred anew (`agentDisc.css`): the gap and the two fades change together or not at all.
  it('ends the last line 2 px over where the lower fades begin, the transcript’s and the list’s beside it', () => {
    const view = render(<Harness />);
    const underLastLine = Number.parseInt(inset(view.getByTestId('main')), 10);

    expect(fadeHeight('frame.css', ".chat-main > .edge-fade[data-edge='bottom']")).toBe(underLastLine - 2);
    expect(fadeHeight('sidebar.css', ".sidebar .edge-fade[data-edge='bottom']")).toBe(underLastLine - 2);
  });
});
