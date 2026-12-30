/**
 * The composer's two shapes (`src/features/chat/fieldFit.ts`): the field shares its
 * line with the controls while what it shows fits there, and takes a row of its own
 * once it does not, always on a phone. jsdom lays nothing out, so the box gets a
 * width here, the room between its controls is set by the test, and words are 7.5 px
 * a character, or as many times more as the text is larger. A scroll bar takes room
 * only where a test says so, as a phone's and most of a Mac's do not.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { Composer } from '../src/features/chat/Composer';
import { FIELD_LINE_PX, FIELD_MAX_LINES } from '../src/features/chat/fieldFit';
import type { Session, SessionState } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { useConnection } from '../src/stores/connection';
import { usePreferences } from '../src/stores/preferences';
import { useSuggestions } from '../src/stores/suggestions';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, KEY, replied } from './inputHistoryChat';

const CHAR_PX = 7.5;
/** Where the first button ends, and what the box leaves before the field. */
const LEAD_END_PX = 44;
const INSET_PX = 3;
/** What the key takes behind a suggested reply, and the space before it. */
const KEY_PX = 40;
/** What a scroll bar on Windows, on Linux or beside a mouse takes of what it scrolls. */
const BAR_PX = 15;

let room = 300;
let boxHeight = 48;
let rowHeight = 40;
let larger = 1;
let narrow = false;
let barred = false;
let resized: ResizeObserverCallback | null = null;
let widthChanged: (() => void) | null = null;

const rect = (left: number, right: number): DOMRect =>
  ({ left, right, top: 0, bottom: 0, width: right - left, height: 0, x: left, y: 0 }) as DOMRect;

/** How tall some words stand at a width. */
const standing = (words: string, width: number): number =>
  words
    .split('\n')
    .reduce((sum, line) => sum + Math.max(1, Math.ceil((line.length * larger * CHAR_PX) / width)), 0) *
  larger * FIELD_LINE_PX;

/** The room its scroll bar takes of a field: it has one while it may and its words are the taller. */
function barIn(of: HTMLTextAreaElement): number {
  const { height, overflow, overflowY } = of.style;
  if (!barred || overflow === 'hidden' || overflowY === 'hidden') return 0;
  return standing(of.value, room) > (Number.parseFloat(height) || larger * FIELD_LINE_PX) ? BAR_PX : 0;
}

beforeEach(() => {
  room = 300;
  boxHeight = 48;
  rowHeight = 40;
  larger = 1;
  narrow = false;
  barred = false;
  resized = null;
  widthChanged = null;
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(function (this: Element) {
    if (barred && this instanceof HTMLTextAreaElement) return room - barIn(this);
    return this.classList.contains('composer-box') ? 740 : 0;
  });
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
    return barred && this instanceof HTMLTextAreaElement ? room : 0;
  });
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockImplementation(function (this: Element) {
    return this.classList.contains('composer-box') ? boxHeight : 0;
  });
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (this: HTMLElement) {
    // The stylesheet cuts a suggested reply at two lines.
    if (this.classList.contains('suggestion-words')) {
      return Math.min(standing(this.textContent ?? '', room - KEY_PX), 2 * larger * FIELD_LINE_PX);
    }
    return this.classList.contains('composer-box-trail') ? rowHeight : 0;
  });
  vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockImplementation(function (this: Element) {
    if (!(this instanceof HTMLTextAreaElement)) return 0;
    return standing(this.value, Number.parseFloat(this.style.width) || room - barIn(this));
  });
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    if (this.classList.contains('composer-box-lead')) return rect(4, LEAD_END_PX);
    if (this.classList.contains('composer-box-options')) {
      return rect(LEAD_END_PX + INSET_PX + room, 700);
    }
    return this.classList.contains('suggestion-key') ? rect(0, KEY_PX) : rect(0, 0);
  });
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: ResizeObserverCallback) {
        resized = callback;
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
    callback(0);
    return 0;
  });
  vi.stubGlobal('cancelAnimationFrame', () => undefined);
  vi.stubGlobal('matchMedia', () => ({
    get matches() {
      return narrow;
    },
    addEventListener: (_: string, changed: () => void) => {
      widthChanged = changed;
    },
    removeEventListener: () => undefined,
  }));
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const session: Session = {
  session_id: 'ses-1',
  device_id: 'dev-1',
  agent: 'claude',
  title: 'Fix flaky auth test',
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'idle',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'claude-sonnet-4-5',
  permission_mode: 'default',
  effort: 'high',
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};

function setup(first: SessionState = 'idle') {
  const page = (state: SessionState) => (
    <Composer
      session={{ ...session, state }}
      agent={claudeAgent}
      deviceOnline
      queue={[]}
      sttEnabled={false}
      question={null}
      onSend={vi.fn().mockResolvedValue(undefined)}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />
  );
  const view = render(page(first));
  return {
    user: userEvent.setup(),
    show: (state: SessionState) => view.rerender(page(state)),
  };
}

const box = () => document.querySelector<HTMLElement>('.composer-box')!;
const hasOwnRow = () => box().hasAttribute('data-expanded');

/** The room beside the field changed: a longer model name, or a narrower window. */
const resize = (px: number) => {
  room = px;
  act(() => resized?.([], {} as ResizeObserver));
};

const fits = (px: number) => 'x'.repeat(Math.floor(px / CHAR_PX));

describe('a field that shares the line with the controls', () => {
  it('takes a row of its own once its words do not fit, and gives it back', async () => {
    const { user } = setup();
    const same = field();
    expect(hasOwnRow()).toBe(false);

    await user.click(same);
    await user.paste(fits(300));
    expect(hasOwnRow()).toBe(false);
    await user.keyboard('x');
    expect(hasOwnRow()).toBe(true);
    await user.keyboard('{Backspace}');
    expect(hasOwnRow()).toBe(false);
  });

  it('is the same field in both shapes, with its focus and its selection', async () => {
    const { user } = setup();
    const same = field();
    await user.click(same);
    await user.paste(fits(300));
    same.setSelectionRange(3, 9);
    resize(200);

    expect(hasOwnRow()).toBe(true);
    expect(field()).toBe(same);
    expect(same).toHaveFocus();
    expect([same.selectionStart, same.selectionEnd]).toEqual([3, 9]);
  });

  it('takes a press anywhere in its cell, and keeps the caret it has', async () => {
    const { user } = setup();
    const cell = document.querySelector('.composer-field')!;
    await user.click(cell);
    expect(field()).toHaveFocus();

    await user.keyboard('after lunch');
    field().setSelectionRange(2, 5);
    const left = vi.fn();
    field().addEventListener('blur', left);
    await user.click(cell);
    expect(left).not.toHaveBeenCalled();
    expect([field().selectionStart, field().selectionEnd]).toEqual([2, 5]);
  });

  it('keeps an input method’s half-typed word', async () => {
    const { user } = setup();
    const same = field();
    await user.click(same);
    const ended = vi.fn();
    same.addEventListener('compositionend', ended);
    same.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }));
    await user.paste(`${fits(300)}ni`);

    expect(hasOwnRow()).toBe(true);
    expect(field()).toBe(same);
    expect(ended).not.toHaveBeenCalled();
  });

  it('needs the row for a second line, however short', async () => {
    const { user } = setup();
    await user.click(field());
    await user.keyboard('a{Shift>}{Enter}{/Shift}');
    expect(hasOwnRow()).toBe(true);
  });

  it('shows a placeholder whole, on a row of its own where there is no room', () => {
    room = 260;
    const { show } = setup();
    expect(field().placeholder.length * CHAR_PX).toBeLessThan(room);
    expect(hasOwnRow()).toBe(false);

    show('running');
    expect(field().placeholder).toBe(strings.compose.queue);
    expect(field().placeholder.length * CHAR_PX).toBeGreaterThan(room);
    expect(hasOwnRow()).toBe(true);
  });

  it('leaves the line when the controls leave it too little room to write in', () => {
    setup();
    resize(159);
    expect(hasOwnRow()).toBe(true);
    resize(300);
    expect(hasOwnRow()).toBe(false);
  });
});

describe('a suggested reply (A83)', () => {
  /** The gateway suggested this for the conversation as it stands. */
  const suggest = (text: string) =>
    act(() => useSuggestions.setState({ suggestions: { [KEY]: { seq: 1, text } } }));

  beforeEach(() => {
    hold([replied(1)]);
    useConnection.setState({ suggestions: { enabled: true } });
    usePreferences.setState({ preferences: { resume_after_limit: false, suggestions: true } });
  });

  afterEach(() => {
    useChat.setState({ sessions: {} });
    useSuggestions.getState().reset();
    useConnection.setState({ suggestions: null });
    usePreferences.setState({ preferences: undefined });
  });

  it('shares the line while it and its key fit there, and takes a row of its own once they do not', () => {
    setup();
    suggest(fits(300 - KEY_PX));
    expect(hasOwnRow()).toBe(false);
    suggest(`${fits(300 - KEY_PX)}x`);
    expect(hasOwnRow()).toBe(true);
    suggest('Yes, commit it');
    expect(hasOwnRow()).toBe(false);
  });

  it('makes the field as tall as its words, two lines at most, and leaves it one line when it goes', async () => {
    const { user } = setup();
    const height = () => field().style.height;
    suggest(fits(300).repeat(2));
    expect(height()).toBe(`${2 * FIELD_LINE_PX}px`);
    suggest(fits(300).repeat(4));
    expect(height()).toBe(`${2 * FIELD_LINE_PX}px`);

    await user.click(field());
    await user.keyboard('n');
    expect(hasOwnRow()).toBe(false);
    expect(height()).toBe(`${FIELD_LINE_PX}px`);
  });
});

describe('a phone', () => {
  it('always gives the field a row of its own, and follows the window', () => {
    narrow = true;
    setup();
    expect(hasOwnRow()).toBe(true);

    narrow = false;
    act(() => widthChanged?.());
    expect(hasOwnRow()).toBe(false);
  });
});

describe('a window whose scroll bars take room', () => {
  const lines = (count: number) => `${count * FIELD_LINE_PX}px`;
  const shape = () => [field().style.height, field().style.overflowY];

  beforeEach(() => {
    barred = true;
    narrow = true;
  });

  it('has none in the field while that can grow, and the field is as tall as its words', async () => {
    const { user, show } = setup();
    show('running');
    expect(field().placeholder.length * CHAR_PX).toBeGreaterThan(room);
    expect(shape()).toEqual([lines(2), 'hidden']);

    // Two full lines, which beside a bar would be three.
    await user.click(field());
    await user.paste(fits(room).repeat(2));
    expect(standing(field().value, room - BAR_PX)).toBe(3 * FIELD_LINE_PX);
    expect(shape()).toEqual([lines(2), 'hidden']);
  });

  it('has one from the ninth line on, and none again at the eighth', async () => {
    const { user } = setup();
    await user.click(field());
    await user.paste(Array(FIELD_MAX_LINES).fill('x').join('\n'));
    expect(shape()).toEqual([lines(FIELD_MAX_LINES), 'hidden']);
    await user.paste('\n');
    expect(shape()).toEqual([lines(FIELD_MAX_LINES), 'auto']);
    await user.keyboard('{Backspace}');
    expect(shape()).toEqual([lines(FIELD_MAX_LINES), 'hidden']);
  });

  it('has one sooner where the window is too low for eight lines', async () => {
    const { user } = setup();
    field().style.maxHeight = lines(3);
    await user.click(field());
    await user.paste('x\nx\nx');
    expect(field().style.overflowY).toBe('hidden');
    await user.paste('\nx');
    expect(field().style.overflowY).toBe('auto');
  });

  it('leaves the end of the words in sight when the bar makes them longer, and a line being read where it is', async () => {
    const { user } = setup();
    const scrolled = field();
    let top = 0;
    Object.defineProperty(scrolled, 'scrollTop', { get: () => top, set: (to: number) => (top = to) });
    Object.defineProperty(scrolled, 'clientHeight', { get: () => Number.parseFloat(scrolled.style.height) });
    await user.click(scrolled);
    // The browser has the caret in sight before the field has grown: here, at the end of ten lines in one.
    top = 9 * FIELD_LINE_PX;
    await user.paste(fits(room).repeat(10));
    expect(top).toBe(standing(scrolled.value, room - BAR_PX));

    top = FIELD_LINE_PX;
    await user.paste('x');
    expect(top).toBe(FIELD_LINE_PX);
  });
});

describe('the lists the row opens', () => {
  // `composerWord.css` makes what they stand on that much taller, so they clear the glass.
  it('are told how far the glass stands over its row', () => {
    setup();
    resize(300);
    expect(box().style.getPropertyValue('--rise')).toBe('0px');

    boxHeight = 96;
    resize(300);
    expect(box().style.getPropertyValue('--rise')).toBe('48px');

    // Larger words make the row itself taller.
    rowHeight = 48;
    boxHeight = 112;
    resize(300);
    expect(box().style.getPropertyValue('--rise')).toBe('56px');
  });
});

describe('text at twice its size', () => {
  /** As a browser enlarges it: the words and their line, and none of the controls. */
  const setupLarger = () => {
    const page = setup();
    larger = 2;
    field().style.lineHeight = `${2 * FIELD_LINE_PX}px`;
    return page;
  };

  it('still shares its line with the controls where it fits there', () => {
    setupLarger();
    const words = field().placeholder.length * 2 * CHAR_PX;
    resize(words + 1);
    expect(hasOwnRow()).toBe(false);
    expect(field().style.height).toBe(`${2 * FIELD_LINE_PX}px`);
    resize(words - 1);
    expect(hasOwnRow()).toBe(true);
  });

  it('asks for twice the room to write in', async () => {
    const { user } = setupLarger();
    await user.type(field(), 'hi');
    resize(319);
    expect(hasOwnRow()).toBe(true);
    resize(320);
    expect(hasOwnRow()).toBe(false);
  });

  it('scrolls past eight of its own lines, as it does at any size', async () => {
    const { user } = setupLarger();
    await user.click(field());
    await user.paste(Array(FIELD_MAX_LINES).fill('x').join('\n'));
    expect(field().style.height).toBe(`${FIELD_MAX_LINES * 2 * FIELD_LINE_PX}px`);
    await user.paste('\nx');
    expect(field().style.height).toBe(`${FIELD_MAX_LINES * 2 * FIELD_LINE_PX}px`);
  });
});
