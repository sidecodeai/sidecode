import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render } from '@testing-library/react';
import { SETTLE_MS, useScrollFollow, type Opening } from '../src/features/chat/useScrollFollow';
import { WAY_DOWN_MS } from '../src/features/chat/useWayDown';
import { cover, resized, stubResizeObserver } from './resizes';

// jsdom has no layout, so the scroller's geometry is simulated on the prototype
// and driven from these two variables.
let scrollHeight = 1000;
const CLIENT_HEIGHT = 400;

const original = {
  scrollHeight: Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollHeight'),
  clientHeight: Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'clientHeight'),
  scrollTo: HTMLElement.prototype.scrollTo,
};

beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, 'scrollHeight', {
    get: () => scrollHeight,
    configurable: true,
  });
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', {
    get: () => CLIENT_HEIGHT,
    configurable: true,
  });
  HTMLElement.prototype.scrollTo = function scrollToStub(this: HTMLElement, options?: unknown) {
    if (options && typeof options === 'object' && 'top' in options) {
      this.scrollTop = (options as ScrollToOptions).top ?? 0;
    }
  } as HTMLElement['scrollTo'];
});

afterAll(() => {
  if (original.scrollHeight) {
    Object.defineProperty(HTMLElement.prototype, 'scrollHeight', original.scrollHeight);
  }
  if (original.clientHeight) {
    Object.defineProperty(HTMLElement.prototype, 'clientHeight', original.clientHeight);
  }
  HTMLElement.prototype.scrollTo = original.scrollTo;
});

beforeEach(() => {
  scrollHeight = 1000;
  stubResizeObserver();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

interface Props {
  revision: number;
  firstKey: string | null;
  /** The detail level: the same blocks drawn differently. */
  redraw?: string;
  /** The line over the rows. */
  over?: string | null;
  onReachTop?: () => void;
}

function Harness(props: Props) {
  const { ref, following, goingDown, jumpToLatest, onScroll } = useScrollFollow({
    revision: props.revision,
    redraw: props.redraw ?? 'detailed',
    firstKey: props.firstKey,
    over: props.over ?? null,
    onReachTop: props.onReachTop ?? (() => {}),
  });
  return (
    <div>
      <div data-testid="scroller" ref={ref} onScroll={onScroll}>
        <div data-testid="rows">
          <button type="button">a step</button>
        </div>
      </div>
      <button type="button" onClick={jumpToLatest}>
        back to latest
      </button>
      <span data-testid="following">{String(following)}</span>
      <span data-testid="going-down">{String(goingDown)}</span>
    </div>
  );
}

function setup(initial: Props) {
  const view = render(<Harness {...initial} />);
  const el = view.getByTestId('scroller');
  return {
    el,
    following: () => view.getByTestId('following').textContent,
    goingDown: () => view.getByTestId('going-down').textContent,
    /** Re-render after growing the content, the way a new event would. */
    update: (next: Props, height = scrollHeight) => {
      scrollHeight = height;
      act(() => view.rerender(<Harness {...next} />));
    },
    /** The rows are as tall as this now, and nothing came. */
    laidOut: (height: number) => {
      scrollHeight = height;
      resized(view.getByTestId('rows'));
    },
    /** The reader presses something in the rows. */
    press: () => act(() => view.getByRole('button', { name: 'a step' }).click()),
    /** The reader scrolls: a wheel, then the scroll it makes. */
    scrollTo: (top: number) => {
      act(() => {
        el.dispatchEvent(new WheelEvent('wheel', { deltaY: top - el.scrollTop }));
      });
      el.scrollTop = top;
      act(() => {
        el.dispatchEvent(new Event('scroll', { bubbles: true }));
      });
    },
    /** The reader asks for the latest: `Back to latest`. */
    jump: () => act(() => view.getByRole('button', { name: 'back to latest' }).click()),
    /** Something else moves the scroller: no hand on it. */
    moveTo: (top: number) => {
      el.scrollTop = top;
      act(() => {
        el.dispatchEvent(new Event('scroll', { bubbles: true }));
      });
    },
  };
}

describe('useScrollFollow', () => {
  it('starts pinned to the bottom', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    expect(h.following()).toBe('true');
    expect(h.el.scrollTop).toBe(1000);
  });

  it('detaches when the user scrolls up and re-attaches at the bottom', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);
    expect(h.following()).toBe('false');
    h.scrollTo(600);
    expect(h.following()).toBe('true');
  });

  it('does not drag the viewport down when a block is appended below', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);

    // Same first key, taller content: the growth is at the tail.
    h.update({ revision: 2, firstKey: 'a' }, 1400);

    expect(h.el.scrollTop).toBe(200);
  });

  it('holds the anchor when an older history page is prepended', () => {
    const h = setup({ revision: 5, firstKey: 'c' });
    h.scrollTo(100);

    // A prepend: the first key changes and 600px of content lands above.
    h.update({ revision: 5, firstKey: 'a' }, 1600);

    expect(h.el.scrollTop).toBe(700);
  });

  // A browser moves the scroller itself as rows come in above the ones on
  // screen, before anything here can measure them.
  it('holds it once where the browser has held it already', () => {
    const h = setup({ revision: 5, firstKey: 'c' });
    h.scrollTo(100);

    h.el.scrollTop = 700;
    h.update({ revision: 5, firstKey: 'a' }, 1600);

    expect(h.el.scrollTop).toBe(700);
  });

  // Up in the composer has older pages read wherever the reader is.
  describe('when the line over the rows comes and goes', () => {
    const LINE = 40;

    it('holds the anchor, and holds it again as the page comes in its place', () => {
      const h = setup({ revision: 5, firstKey: 'c' });
      h.scrollTo(300);

      h.update({ revision: 5, firstKey: 'c', over: 'loading' }, 1000 + LINE);
      expect(h.el.scrollTop).toBe(300 + LINE);

      h.update({ revision: 5, firstKey: 'a' }, 1600);
      expect(h.el.scrollTop).toBe(900);
    });

    it('holds it when the page could not be read', () => {
      const h = setup({ revision: 5, firstKey: 'c' });
      h.scrollTo(300);
      h.update({ revision: 5, firstKey: 'c', over: 'loading' }, 1000 + LINE);
      h.update({ revision: 5, firstKey: 'c' }, 1000);
      expect(h.el.scrollTop).toBe(300);
    });

    it('is shown to a reader at the very top', () => {
      const h = setup({ revision: 5, firstKey: 'c' });
      h.scrollTo(0);
      h.update({ revision: 5, firstKey: 'c', over: 'loading' }, 1000 + LINE);
      expect(h.el.scrollTop).toBe(0);
    });
  });

  it('follows the tail while attached, and again on return', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.update({ revision: 2, firstKey: 'a' }, 1200);
    expect(h.el.scrollTop).toBe(1200);

    h.scrollTo(100);
    h.update({ revision: 3, firstKey: 'a' }, 1400);
    expect(h.el.scrollTop).toBe(100);

    h.scrollTo(1000);
    expect(h.following()).toBe('true');
    h.update({ revision: 4, firstKey: 'a' }, 1600);
    expect(h.el.scrollTop).toBe(1600);
  });

  it('does not move the anchor when the redraw changes the first row', () => {
    const h = setup({ revision: 5, firstKey: 'c', redraw: 'simple' });
    h.scrollTo(100);

    h.update({ revision: 5, firstKey: 'a', redraw: 'detailed' }, 1600);

    expect(h.el.scrollTop).toBe(100);
  });

  it('asks for older history once the reader reaches the top', () => {
    const onReachTop = vi.fn();
    const h = setup({ revision: 1, firstKey: 'a', onReachTop });
    h.scrollTo(40);
    expect(onReachTop).toHaveBeenCalled();
  });

  // An opening placed near the top is not the reader asking for more.
  it('asks for none before the reader has scrolled themselves', () => {
    const onReachTop = vi.fn();
    const h = setup({ revision: 1, firstKey: 'a', onReachTop });
    h.moveTo(40);
    expect(onReachTop).not.toHaveBeenCalled();

    h.scrollTo(30);
    expect(onReachTop).toHaveBeenCalledTimes(1);
  });
});

describe('back to latest', () => {
  it.each([
    ['goes down to it smoothly', false, 'smooth'],
    ['is there at once for a reader who asked for less motion', true, 'auto'],
  ])('%s', (_, reduce, behavior) => {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: reduce && query === '(prefers-reduced-motion: reduce)',
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);
    const scrolled = vi.spyOn(HTMLElement.prototype, 'scrollTo');

    h.jump();

    expect(scrolled.mock.calls).toEqual([[{ top: 1000, behavior }]]);
    expect(h.goingDown()).toBe(String(!reduce));
    expect(h.following()).toBe(String(reduce));
  });

  /** Two hundred pixels into the way down from 200 to 600, which the browser takes its time for. */
  const onTheWay = () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);
    const scrolled = vi.spyOn(HTMLElement.prototype, 'scrollTo').mockImplementation(() => undefined);
    h.jump();
    h.moveTo(400);
    return { ...h, scrolled };
  };

  it('is on its way until it is there, whatever comes meanwhile', () => {
    const h = onTheWay();
    h.update({ revision: 2, firstKey: 'a' }, 1200);
    h.moveTo(590);
    expect(h.goingDown()).toBe('true');
    expect(h.following()).toBe('false');

    h.moveTo(600);
    expect(h.goingDown()).toBe('false');
    expect(h.following()).toBe('true');
  });

  // The way down takes a while and leads to where the end was at the press.
  it.each([
    ['much', 1200],
    ['no more than leaves the end in reach', 1034],
  ])('ends at the end though %s came on the way', (_, height) => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);
    const scrolled = vi.spyOn(HTMLElement.prototype, 'scrollTo').mockImplementation(() => undefined);

    h.jump();
    h.moveTo(400);
    h.laidOut(height);
    h.moveTo(590);
    expect(scrolled).toHaveBeenCalledTimes(1);

    h.moveTo(600);
    expect(scrolled).toHaveBeenLastCalledWith({ top: height, behavior: 'auto' });
    expect(h.following()).toBe('true');
  });

  type Hand = (h: ReturnType<typeof onTheWay>) => void;
  const key = (name: string): Hand => () =>
    act(() => void document.body.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true })));
  const wheel = (deltaY: number): Hand => ({ el }) =>
    act(() => void el.dispatchEvent(new WheelEvent('wheel', { deltaY })));
  const touch = (...types: string[]): Hand => ({ el }) =>
    act(() => types.forEach((type) => el.firstElementChild!.dispatchEvent(new Event(type, { bubbles: true }))));

  // A browser carries on to the end, whatever the hand does: it has to be told.
  it.each<[string, Hand]>([
    ['the wheel, upwards', wheel(-100)],
    ['a finger that drags the rows', touch('pointerdown', 'touchstart', 'touchmove')],
    ['a key that goes up', key('PageUp')],
    ['the scroll bar', ({ el }) => act(() => void el.dispatchEvent(new Event('pointerdown')))],
  ])('is stopped by %s, and leads nobody on', (_, hand) => {
    const h = onTheWay();
    hand(h);
    expect(h.scrolled).toHaveBeenLastCalledWith({ top: 399, behavior: 'auto' });
    expect(h.goingDown()).toBe('false');
    expect(h.following()).toBe('false');

    h.update({ revision: 2, firstKey: 'a' }, 1200);
    h.moveTo(600);
    expect(h.scrolled).toHaveBeenCalledTimes(2);
    expect(h.following()).toBe('false');
  });

  // The second click of a double one lands on what was under the control.
  it.each<[string, Hand]>([
    ['the wheel, downwards', wheel(100)],
    ['a key that goes down', key('PageDown')],
    ['a tap', touch('pointerdown', 'touchstart', 'touchend', 'click')],
    ['a press on a step', (h) => h.press()],
  ])('goes on to the end through %s', (_, hand) => {
    const h = onTheWay();
    hand(h);
    expect(h.scrolled).toHaveBeenCalledTimes(1);
    expect(h.goingDown()).toBe('true');

    h.update({ revision: 2, firstKey: 'a' }, 1200);
    h.moveTo(600);
    expect(h.scrolled).toHaveBeenLastCalledWith({ top: 1200, behavior: 'auto' });
    expect(h.following()).toBe('true');
  });

  // The focus goes to another row, say, and the browser takes the list there.
  it('is over after two seconds, should something else have led the list elsewhere', () => {
    vi.useFakeTimers();
    const h = onTheWay();
    act(() => void vi.advanceTimersByTime(WAY_DOWN_MS));
    expect(h.goingDown()).toBe('false');
    expect(h.following()).toBe('false');
  });

  // Holding the rows on screen moves the list, which stops the browser.
  it('sets out again when older history lands on the way', () => {
    vi.useFakeTimers();
    const pass = (ms: number) => act(() => void vi.advanceTimersByTime(ms));
    const h = onTheWay();
    pass(WAY_DOWN_MS - 1);
    h.update({ revision: 1, firstKey: 'older' }, 1600);
    expect(h.el.scrollTop).toBe(1000);
    expect(h.scrolled).toHaveBeenLastCalledWith({ top: 1600, behavior: 'smooth' });

    pass(WAY_DOWN_MS - 1);
    h.moveTo(1190);
    expect(h.goingDown()).toBe('true');
    h.moveTo(1200);
    expect(h.following()).toBe('true');
  });

  it('asks for no older history on the way down from the top', () => {
    const onReachTop = vi.fn();
    const h = setup({ revision: 1, firstKey: 'a', onReachTop });
    h.scrollTo(40);
    vi.spyOn(HTMLElement.prototype, 'scrollTo').mockImplementation(() => undefined);
    onReachTop.mockClear();

    h.jump();
    h.moveTo(80);
    expect(onReachTop).not.toHaveBeenCalled();
  });

  // The rows can shrink up to where the reader is, which no scroll tells.
  it('follows again though there is no way left to go', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(500);
    h.laidOut(900);

    h.jump();
    h.laidOut(1000);

    expect(h.el.scrollTop).toBe(1000);
    expect(h.following()).toBe('true');
  });
});

/**
 * The dock floats over the transcript, which is padded clear of it
 * (`overlayInsets.ts`): a line typed or a notice over the composer makes that
 * padding, and so the content, taller without a row having arrived.
 */
describe('a dock that changes height', () => {
  it('keeps the last row clear of it for a reader at the tail', () => {
    const h = setup({ revision: 1, firstKey: 'a' });

    scrollHeight = 1100;
    resized(h.el);
    expect(h.el.scrollTop).toBe(1100);

    scrollHeight = 1000;
    resized(h.el);
    expect(h.el.scrollTop).toBe(1000);
    expect(h.following()).toBe('true');
  });

  it('leaves the rows of a reader who is away where they are', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);

    scrollHeight = 1100;
    resized(h.el);

    expect(h.el.scrollTop).toBe(200);
    expect(h.following()).toBe('false');
  });

  it('is not taken for a page of older history', () => {
    const insets = { top: 84, bottom: 96 };
    cover(insets);
    const h = setup({ revision: 5, firstKey: 'c' });
    h.scrollTo(100);

    // Four lines are typed, and then 600 px of history lands above.
    insets.bottom = 196;
    scrollHeight = 1100;
    resized(h.el);
    h.update({ revision: 5, firstKey: 'a' }, 1700);

    expect(h.el.scrollTop).toBe(700);
  });
});

/**
 * The rows change height with no event as well: a step has one only while its
 * computer is offline, the line at the end says more, a card is folded once it
 * was measured.
 */
describe('rows that change height with nothing new in them', () => {
  it('keep a reader at the end there', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(600);

    h.laidOut(1034);
    expect(h.el.scrollTop).toBe(1034);

    h.laidOut(1000);
    expect(h.el.scrollTop).toBe(1000);
    expect(h.following()).toBe('true');
  });

  // The scroll event of a pin comes with the next frame, before the new height does.
  it('keep a reader there though the last pin is reported only once they grew again', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.update({ revision: 2, firstKey: 'a' }, 1200);

    scrollHeight = 1800;
    h.moveTo(1200);
    expect(h.following()).toBe('true');

    h.laidOut(1800);
    expect(h.el.scrollTop).toBe(1800);
  });

  it('stay where they are for a reader who is away', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);

    h.laidOut(1034);

    expect(h.el.scrollTop).toBe(200);
    expect(h.following()).toBe('false');
  });

  it('are not taken for a page of older history', () => {
    const h = setup({ revision: 5, firstKey: 'c' });
    h.scrollTo(100);

    // The reader opens a step 300 px tall, and then 600 px of history lands above.
    h.laidOut(1300);
    h.update({ revision: 5, firstKey: 'a' }, 1900);

    expect(h.el.scrollTop).toBe(700);
  });

  it('do not pull a reader at the end down from what they open there', () => {
    const asked: FrameRequestCallback[] = [];
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => asked.push(callback));
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(600);

    h.press();
    scrollHeight = 1300;
    act(() => asked.splice(0).forEach((callback) => callback(0)));
    h.laidOut(1300);

    expect(h.el.scrollTop).toBe(600);
    expect(h.following()).toBe('false');
  });

  it('do not cut the way down to the latest short', () => {
    const h = setup({ revision: 1, firstKey: 'a' });
    h.scrollTo(200);
    const scrolled = vi.spyOn(HTMLElement.prototype, 'scrollTo').mockImplementation(() => undefined);

    h.jump();
    // The runs of steps that grew meanwhile are cut again.
    h.laidOut(900);
    expect(scrolled).toHaveBeenCalledTimes(1);

    h.moveTo(500);
    h.laidOut(960);
    expect(scrolled).toHaveBeenLastCalledWith({ top: 960, behavior: 'auto' });
  });
});

/**
 * `docs/DESIGN.md` § "Reading position": a conversation opens with its opening
 * row's top just under the header, less a small margin, and the row is held
 * there while the rows above it settle — until the reader takes over or two
 * seconds have passed.
 */
describe('the opening', () => {
  /** What the header and the dock cover; the rows are padded clear of both. */
  let insets = { top: 0, bottom: 0 };
  /** Where each row's box starts in the content; a row is 100 px tall. */
  let offsets: Record<string, number> = {};
  const original = HTMLElement.prototype.getBoundingClientRect;

  beforeAll(() => {
    HTMLElement.prototype.getBoundingClientRect = function rect(this: HTMLElement) {
      const scroller = document.querySelector<HTMLElement>('[data-testid="scroller"]');
      const at = this === scroller ? 0 : (offsets[this.dataset.box ?? ''] ?? 0) - (scroller?.scrollTop ?? 0);
      const height = this === scroller ? CLIENT_HEIGHT : 100;
      return { top: at, bottom: at + height, left: 0, right: 0, width: 0, height, x: 0, y: at } as DOMRect;
    };
  });

  afterAll(() => {
    HTMLElement.prototype.getBoundingClientRect = original;
  });

  beforeEach(() => {
    insets = { top: 0, bottom: 0 };
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  const ROWS = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j'];

  /** The rows stacked from the header down, and the content as tall as they and the padding are. */
  const stack = (rows: string[]) => {
    offsets = Object.fromEntries(rows.map((key, index) => [key, insets.top + index * 100]));
    scrollHeight = insets.top + rows.length * 100 + insets.bottom;
  };

  function OpeningHarness({ opening, rows, revision }: { opening: Opening; rows: string[]; revision: number }) {
    const { ref, following, onScroll } = useScrollFollow({
      revision,
      redraw: 'detailed',
      firstKey: rows[0] ?? null,
      onReachTop: () => {},
      opening,
    });
    return (
      <div>
        <div data-testid="scroller" ref={ref} onScroll={onScroll}>
          <div>
            {rows.map((key) => (
              <div key={key} data-row-key={key}>
                <p data-box={key}>{key}</p>
              </div>
            ))}
          </div>
        </div>
        <span data-testid="following">{String(following)}</span>
      </div>
    );
  }

  function open(opening: Opening, rows = ROWS) {
    stack(rows);
    const view = render(<OpeningHarness opening={opening} rows={rows} revision={1} />);
    const el = view.getByTestId('scroller');
    return {
      el,
      following: () => view.getByTestId('following').textContent,
      rerender: (next: Opening, nextRows = rows, revision = 2) =>
        act(() => view.rerender(<OpeningHarness opening={next} rows={nextRows} revision={revision} />)),
    };
  }

  const row = (key: string): Opening => ({ kind: 'row', key });

  it('puts the row at the top, less a small margin, and does not follow the tail', () => {
    const h = open(row('e'));
    expect(h.el.scrollTop).toBe(388);
    expect(h.following()).toBe('false');
  });

  it('puts it as far under the header that floats over the transcript', () => {
    insets = { top: 84, bottom: 96 };
    cover(insets);
    const h = open(row('e'));
    // The row starts at 484 in the content, so it shows at 96: the header, and the margin.
    expect(h.el.scrollTop).toBe(388);
    expect(h.following()).toBe('false');
  });

  it('is placed again as the dock grows while it is held', () => {
    insets = { top: 84, bottom: 96 };
    cover(insets);
    const h = open(row('i'));
    // The last two rows fit between the header and the dock: the tail.
    expect(h.following()).toBe('true');

    // A draft of several lines is put back into the field: they no longer do.
    insets.bottom = 196;
    stack(ROWS);
    resized(h.el);

    expect(h.el.scrollTop).toBe(788);
    expect(h.following()).toBe('false');
  });

  it('opens at the bottom, following, when the rest fits under the row', () => {
    const h = open(row('i'));
    // The end is 600; the stubbed `scrollTo` does not clamp the follow's own pin.
    expect(h.el.scrollTop).toBeGreaterThanOrEqual(600);
    expect(h.following()).toBe('true');
  });

  // Following from a few lines short of the end, it would leave those under the
  // dock with no way shown to get to them.
  it('goes to the very end when the rest all but fits', () => {
    const h = open(row('g'));
    // The Markdown of its rows arrives, and it is placed again: the row's place
    // is 588, the end 600.
    resized(h.el.firstElementChild!);
    expect(h.el.scrollTop).toBeGreaterThanOrEqual(600);
    expect(h.following()).toBe('true');
  });

  it('waits at the tail until it is decided, then goes to the row', () => {
    const h = open({ kind: 'wait' });
    expect(h.el.scrollTop).toBe(1000);

    h.rerender(row('c'));

    expect(h.el.scrollTop).toBe(188);
  });

  it('holds the row while the rows above it settle', () => {
    const h = open(row('e'));

    // The rows above grew by 150 px between them, as Markdown arriving does.
    offsets = { ...offsets, e: 550 };
    scrollHeight = 1150;
    h.rerender(row('e'), ROWS, 3);

    expect(h.el.scrollTop).toBe(538);
  });

  it('lets the reader take it from there', () => {
    const h = open(row('e'));
    act(() => {
      h.el.dispatchEvent(new Event('wheel'));
    });
    h.el.scrollTop = 100;

    offsets = { ...offsets, e: 550 };
    scrollHeight = 1150;
    h.rerender(row('e'), ROWS, 3);

    expect(h.el.scrollTop).toBe(100);
  });

  it('is not moved again after a touch', () => {
    const h = open(row('e'));
    act(() => {
      h.el.dispatchEvent(new Event('touchstart'));
    });

    offsets = { ...offsets, e: 550 };
    h.rerender(row('e'), ROWS, 3);

    expect(h.el.scrollTop).toBe(388);
  });

  it('is let go two seconds after it was placed', () => {
    vi.useFakeTimers();
    const h = open(row('e'));
    act(() => {
      vi.advanceTimersByTime(SETTLE_MS);
    });

    offsets = { ...offsets, e: 550 };
    h.rerender(row('e'), ROWS, 3);

    expect(h.el.scrollTop).toBe(388);
  });
});
