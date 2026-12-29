/**
 * A panel goes along with the button it hangs on for as long as the window shows any of that. Once
 * the button has left the window whole, over its upper edge or under its lower one, the panel closes:
 * it would lie alone over the bar at the top, cut by the window's edge. The page stays where the
 * reader has scrolled it to.
 */
import { useRef } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { Popover } from '../src/components/Popover';
import { useAnchoredPanel } from '../src/components/useAnchoredPanel';

const HEIGHT = 36;
/** How much taller at each end is what a popover hangs on than the button in it, as in a row of filters. */
const AROUND = 8;
/** What a panel leaves between itself and what it hangs on. */
const GAP = 6;

const box = (top: number, height: number): DOMRect =>
  ({ left: 100, right: 300, width: 200, top, bottom: top + height, height, x: 100, y: top }) as DOMRect;

/** Where the button stands in the window; null while it is not drawn at all. */
let button: number | null = 300;

const onClose = vi.fn();

function Anchored() {
  const anchor = useRef<HTMLButtonElement>(null);
  const panel = useAnchoredPanel({ anchor, side: 'bottom', align: 'start', onClose });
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

const opener = (): HTMLElement => screen.getByRole('button', { name: 'Opener' });
const panel = (): HTMLElement | null => document.querySelector('.popover-panel');

const showPopover = (): void => {
  render(
    <>
      <Popover label="Opener">{() => <input aria-label="Field" />}</Popover>
      <input aria-label="Elsewhere" />
    </>,
  );
  fireEvent.click(opener());
};

const showAnchored = (): void => void render(<Anchored />);

const scrollTo = (top: number): void => {
  button = top;
  fireEvent.scroll(document);
};

beforeEach(() => {
  button = 300;
  onClose.mockReset();
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    if (this.matches('.popover-panel')) return box(0, 120);
    if (button === null) return { left: 0, right: 0, top: 0, bottom: 0, width: 0, height: 0 } as DOMRect;
    return this.matches('.popover-root') ? box(button - AROUND, HEIGHT + 2 * AROUND) : box(button, HEIGHT);
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe.each([
  ['a popover', showPopover, () => panel() === null, AROUND],
  ['a panel placed beside its button', showAnchored, () => onClose.mock.calls.length > 0, 0],
])('%s', (_, show, closed, around) => {
  it('goes along while the window shows a strip of its button', () => {
    show();
    scrollTo(1 - HEIGHT);
    expect(closed()).toBe(false);
    expect(panel()!.style.top).toBe(`${1 + around + GAP}px`);

    scrollTo(window.innerHeight - 1);
    expect(closed()).toBe(false);
  });

  it('stays while an iPhone shows the page enlarged, whose window is then the part on screen', () => {
    vi.spyOn(document.documentElement, 'clientHeight', 'get').mockReturnValue(window.innerHeight);
    vi.stubGlobal('innerHeight', 200);
    show();
    scrollTo(290);
    expect(closed()).toBe(false);
  });

  it.each([
    ['upper', () => -HEIGHT],
    ['lower', () => window.innerHeight],
  ])('closes once that has gone over the %s edge of the window', (_edge, top) => {
    show();
    scrollTo(top());
    expect(closed()).toBe(true);
  });
});

describe('the focus, when a scroll closes', () => {
  it('a popover it is in, goes back to the button and does not take the page there', () => {
    showPopover();
    screen.getByLabelText('Field').focus();
    const focus = vi.spyOn(HTMLElement.prototype, 'focus');

    scrollTo(-HEIGHT);
    expect(panel()).toBeNull();
    expect(opener()).toHaveFocus();
    expect(focus.mock.calls).toEqual([[{ preventScroll: true }]]);
  });

  it('a popover it is not in, stays where it is', () => {
    showPopover();
    const elsewhere = screen.getByLabelText('Elsewhere');
    elsewhere.focus();

    scrollTo(-HEIGHT);
    expect(panel()).toBeNull();
    expect(elsewhere).toHaveFocus();
  });

  it('a panel that has it, is for the opener to give back, as when the window is resized', () => {
    showAnchored();
    scrollTo(-HEIGHT);
    expect(onClose.mock.calls).toEqual([[true]]);
  });
});

describe('a popover in a window that changes its size', () => {
  it('closes with a button that is not drawn any more', () => {
    showPopover();
    button = null;
    fireEvent(window, new Event('resize'));
    expect(panel()).toBeNull();
  });

  it('stays with one that has only moved', () => {
    showPopover();
    button = 200;
    fireEvent(window, new Event('resize'));
    expect(panel()!.style.top).toBe(`${200 + HEIGHT + AROUND + GAP}px`);
  });
});

describe('a button that a key presses while the page is scrolled away from it', () => {
  const into = (): ReturnType<typeof vi.fn> =>
    vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(() => {
      button = 100;
    });

  it('comes back into the window, and its panel opens beside it', () => {
    const brought = into();
    button = -200;
    showPopover();
    expect(brought.mock.contexts).toEqual([opener()]);
    expect(panel()!.style.top).toBe(`${100 + HEIGHT + AROUND + GAP}px`);
  });

  it('leaves the page where it is while the window shows any of it', () => {
    const brought = into();
    button = 1 - HEIGHT;
    showPopover();
    expect(brought).not.toHaveBeenCalled();
    expect(panel()!.style.top).toBe(`${1 + AROUND + GAP}px`);
  });
});
