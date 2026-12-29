/**
 * What a panel is placed in is the window as far as it can be seen (`popoverPlacement.ts`). A scroll
 * bar that takes room at its side, as on Windows, on Linux and on a Mac with a mouse, lies over
 * whatever is under it, and `innerWidth` counts it in: at the right edge a panel ended 7 px under the
 * bar. Of its height a phone gives two numbers, and each is too low at times. The root's `clientHeight`
 * stays as it is under the address bar after that has gone. `innerHeight` is only the part on screen
 * while an iPhone shows the page enlarged. A panel measured by the lower one covers its own button.
 */
import { useRef } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { ContextMenu } from '../src/components/ContextMenu';
import { Popover } from '../src/components/Popover';
import { TooltipButton } from '../src/components/TooltipButton';
import { useAnchoredPanel } from '../src/components/useAnchoredPanel';
import { TOOLTIP_REST_MS } from '../src/components/useTooltip';

const SCROLL_BAR = 15;
const ADDRESS_BAR = 56;
/** How much an iPhone enlarges a page for a field of 13 px letters, about. */
const ENLARGED = 1.25;
/** What every panel keeps clear of the edge it is placed by. */
const EDGE = 8;
/** What a panel leaves between itself and its button. */
const GAP = 6;

const PANEL = { width: 200, height: 120 };
/** A button in the corner of the page, where what it opens has no room to its right nor below. */
const BUTTON = { left: 968, top: 700, width: 36, height: 36 };

const box = (left: number, top: number, width: number, height: number): DOMRect =>
  ({ left, top, width, height, right: left + width, bottom: top + height, x: left, y: top }) as DOMRect;

const placed = (): HTMLElement => document.querySelector<HTMLElement>('.popover-panel, .tooltip')!;

const nothing = (): void => undefined;

function Anchored() {
  const anchor = useRef<HTMLButtonElement>(null);
  const panel = useAnchoredPanel({ anchor, side: 'top', align: 'start', onClose: nothing });
  return (
    <>
      <button type="button" ref={anchor}>
        Opener
      </button>
      <div className="popover-panel" ref={panel}>
        Words
      </div>
    </>
  );
}

const showPopover = (): void => {
  render(
    <Popover label="Opener" side="top">
      {() => 'Words'}
    </Popover>,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Opener' }));
};

const showAnchored = (): void => void render(<Anchored />);

const showRowMenu = (): void =>
  void render(
    <ContextMenu
      at={{ x: BUTTON.left, y: BUTTON.top }}
      anchor={document.body}
      label="Row"
      items={[{ id: 'words', label: 'Words', onSelect: nothing }]}
      onClose={nothing}
    />,
  );

const showTooltip = (): void => {
  render(
    <TooltipButton label="Words" onClick={nothing}>
      <svg aria-hidden />
    </TooltipButton>,
  );
  fireEvent.pointerEnter(screen.getByRole('button', { name: 'Words' }), { pointerType: 'mouse' });
  act(() => void vi.advanceTimersByTime(TOOLTIP_REST_MS));
};

beforeEach(() => {
  vi.useFakeTimers();
  const page = document.documentElement;
  vi.spyOn(page, 'clientWidth', 'get').mockReturnValue(window.innerWidth - SCROLL_BAR);
  vi.spyOn(page, 'clientHeight', 'get').mockReturnValue(window.innerHeight - ADDRESS_BAR);
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    return this.matches('.popover-panel, .tooltip')
      ? box(0, 0, PANEL.width, PANEL.height)
      : box(BUTTON.left, BUTTON.top, BUTTON.width, BUTTON.height);
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('beside a scroll bar', () => {
  it.each([
    ['a popover', showPopover],
    ['a panel placed beside its button', showAnchored],
    ["a row's menu", showRowMenu],
    ['a tooltip', showTooltip],
  ])('%s ends before the bar, as far from it as from the edge of a window without one', (_, show) => {
    show();
    const end = Number.parseFloat(placed().style.left) + PANEL.width;
    expect(end).toBe(window.innerWidth - SCROLL_BAR - EDGE);
  });
});

const enlarge = (): void => {
  vi.spyOn(document.documentElement, 'clientHeight', 'get').mockReturnValue(window.innerHeight);
  vi.stubGlobal('innerHeight', window.innerHeight / ENLARGED);
};

describe.each([
  ['a window taller than the page was laid out for', nothing],
  ['a page that an iPhone shows enlarged', enlarge],
])('in %s', (_where, arrange) => {
  const whole = window.innerHeight;

  beforeEach(arrange);

  it.each([
    ['a popover', showPopover, GAP],
    ['a panel placed beside its button', showAnchored, GAP],
    ["a row's menu", showRowMenu, 0],
  ])('%s opens upwards from what it belongs to', (_, show, gap) => {
    show();
    expect(placed().style.top).toBe('');
    expect(placed().style.bottom).toBe(`${whole - BUTTON.top + gap}px`);
  });

  it('a panel placed beside its button is as tall as there is room over that', () => {
    showAnchored();
    expect(placed().style.maxHeight).toBe(`${BUTTON.top - GAP - EDGE}px`);
  });
});
