/**
 * The jump-to-latest control. `docs/DESIGN.md` § "Reading position": it is on
 * screen as soon as the reader scrolls away, whether or not anything new has
 * arrived, because paging up through history needs a way back down too.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Timeline } from '../src/features/chat/Timeline';
import { en } from '../src/strings';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import {
  addOptimistic,
  applyEvent,
  emptyTimeline,
  mergeHistory,
  replaceBlock,
  type TimelineState,
} from '../src/stores/timeline';
import type { Device, Session, SessionEvent } from '../src/protocol/types';
import { CLAUDE_WORDS, endedAtLimit, scheduled, wentWrong } from './limitStops';
import { resized, stubResizeObserver } from './resizes';
import { numbered, timelineOf, tool } from './timelineItems';

// jsdom has no layout, so the scroller's geometry is simulated on the prototype
// and driven from these two variables, as in `useScrollFollow.test.tsx`.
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

/** The computer the conversation runs on goes away, or comes back. */
const computer = (online: boolean) =>
  act(() => useDevices.setState({ devices: [{ device_id: 'dev', name: 'mac-studio', online } as Device] }));

/** What the page knows of the conversation, which is at rest unless told otherwise. */
const conversation = (more: Partial<Session> = {}) => {
  const session = { session_id: 'ses', device_id: 'dev', state: 'idle', turn: null, ...more } as Session;
  useSessions.setState({ sessions: { 'dev/ses': session } });
};

beforeEach(() => {
  scrollHeight = 1000;
  useSettings.setState({ timelineDetail: 'detailed' });
  conversation();
  computer(true);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  useSessions.setState({ sessions: {} });
  useDevices.setState({ devices: [] });
});

const notice = (seq: number, text: string): SessionEvent =>
  ({ seq, ts: 1_000 + seq, kind: 'notice', level: 'info', text }) as SessionEvent;

const toolCall = (seq: number): SessionEvent =>
  ({
    seq,
    ts: 2_000 + seq,
    kind: 'tool_call',
    block_id: `t${seq}`,
    tool: 'Read',
    tool_kind: 'read',
    title: `file-${seq}.ts`,
    status: 'succeeded',
    started_at: 2_000,
    ended_at: 2_100,
  }) as SessionEvent;

/** A34: a teammate's report, which Claude Code files as a user turn. */
const agentMessage = (seq: number): SessionEvent =>
  ({
    seq,
    ts: 3_000 + seq,
    kind: 'user_message',
    block_id: `ag${seq}`,
    source: 'agent',
    text: `recon-${seq}: reporting back`,
  }) as SessionEvent;

const stateOf = (...events: SessionEvent[]): TimelineState => events.reduce(applyEvent, emptyTimeline());

function setup(initial: TimelineState, onOpenFull: () => Promise<void> = () => Promise.resolve()) {
  const onLoadOlder = vi.fn();
  const element = (timeline: TimelineState) => (
    <Timeline
      sessionKey="dev/ses"
      current
      pagesAsked={1}
      timeline={timeline}
      historyLoading={false}
      historyHasMore
      historyLoaded
      repairing={false}
      error={null}
      onRetry={vi.fn()}
      onOpenFull={onOpenFull}
      onApprove={vi.fn().mockResolvedValue(undefined)}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onLoadOlder={onLoadOlder}
    />
  );
  const view = render(element(initial));
  const scroller = document.querySelector('.timeline') as HTMLElement;
  /** The list is moved, by the browser itself unless a hand came first. */
  const moveTo = (top: number) => {
    scroller.scrollTop = top;
    act(() => {
      scroller.dispatchEvent(new Event('scroll', { bubbles: true }));
    });
  };
  return {
    onLoadOlder,
    moveTo,
    scroller,
    /** The control, or null while the timeline is following the tail. */
    button: () => screen.queryByRole('button', { name: /back to latest/i }),
    /** Re-render after growing the content, the way a new event would. */
    update: (next: TimelineState, height = scrollHeight) => {
      scrollHeight = height;
      act(() => view.rerender(element(next)));
    },
    /** The reader scrolls: a wheel, then the scroll it makes. */
    scrollTo: (top: number) => {
      act(() => {
        scroller.dispatchEvent(new WheelEvent('wheel', { deltaY: top - scroller.scrollTop }));
      });
      moveTo(top);
    },
  };
}

/** The rows are as tall as this now, which a browser reports once it has laid them out. */
const laidOut = (scroller: HTMLElement, height: number) => {
  scrollHeight = height;
  resized(scroller.firstElementChild as Element);
};

/** The lines of steps on screen, as they read. */
const steps = (): (string | null)[] =>
  [...document.querySelectorAll('.step > .hint-row .hint-words')].map((line) => line.textContent);

describe('back to latest', () => {
  it('is absent while the timeline follows the tail', () => {
    const h = setup(stateOf(notice(1, 'one')));
    expect(h.button()).toBeNull();
  });

  it('appears as soon as the reader scrolls away, with nothing new to show', () => {
    const h = setup(stateOf(notice(1, 'one')));
    h.scrollTo(300);

    const button = h.button();
    expect(button).not.toBeNull();
    // Round, arrow only: the count widens it into a capsule, and nothing else.
    expect(button?.textContent).toBe('');
    expect(button?.className).toBe('back-to-latest');
    expect(button).toHaveAttribute('title', 'Back to latest');
  });

  it('counts the blocks that land while the reader is away', () => {
    const h = setup(stateOf(notice(1, 'one')));
    h.scrollTo(300);

    h.update(stateOf(notice(1, 'one'), notice(2, 'two')), 1200);
    expect(h.button()).toHaveTextContent('1 new');
    expect(h.button()?.className).toContain('counted');

    h.update(stateOf(notice(1, 'one'), notice(2, 'two'), notice(3, 'three')), 1400);
    expect(h.button()).toHaveTextContent('2 new');
    // The words move into the accessible name; the face carries the count.
    expect(screen.getByRole('button', { name: 'Back to latest, 2 new' })).toBeInTheDocument();
  });

  it('returns to the bottom and clears the count when clicked', async () => {
    const user = userEvent.setup();
    const h = setup(stateOf(notice(1, 'one')));
    h.scrollTo(300);
    h.update(stateOf(notice(1, 'one'), notice(2, 'two')), 1200);
    expect(h.button()).toHaveTextContent('1 new');

    const button = h.button();
    if (!button) throw new Error('the control should be on screen');
    await user.click(button);

    expect(h.scroller.scrollTop).toBe(1200);
    expect(h.button()).toBeNull();
  });

  describe('while the browser takes the reader down', () => {
    /** One came while the reader was 300 px down, and they press; the end is at 800. */
    const pressed = () => {
      const h = setup(stateOf(notice(1, 'one')));
      h.scrollTo(300);
      h.update(stateOf(notice(1, 'one'), notice(2, 'two')), 1200);
      vi.spyOn(HTMLElement.prototype, 'scrollTo').mockImplementation(() => undefined);
      act(() => h.button()?.click());
      return h;
    };
    const three = () => stateOf(notice(1, 'one'), notice(2, 'two'), notice(3, 'three'));

    it('is gone from the press on', () => {
      const h = pressed();
      expect(h.button()).toBeNull();
      h.moveTo(320);
      expect(h.button()).toBeNull();
      h.update(three(), 1400);
      h.moveTo(700);
      expect(h.button()).toBeNull();
      h.moveTo(800);
      expect(h.button()).toBeNull();
    });

    it('comes back with all that was missed when the reader stops there', () => {
      const h = pressed();
      h.moveTo(500);
      h.scrollTo(450);
      expect(h.button()).toHaveTextContent('1 new');
      h.update(three(), 1400);
      expect(h.button()).toHaveTextContent('2 new');
    });
  });

  // Cut on arrival, it would take the end away from under the reader.
  it('cuts a long run of steps at the press', () => {
    useSettings.setState({ timelineDetail: 'simple' });
    const lines = () => document.querySelectorAll('.timeline-row').length;
    const kinds = ['read', 'shell', 'edit', 'search'] as const;
    const run = (length: number) =>
      stateOf(
        notice(1, 'one'),
        ...Array.from({ length }, (_, i) => ({ ...toolCall(i + 2), tool_kind: kinds[i % 4] }) as SessionEvent),
      );
    const h = setup(run(2));
    h.scrollTo(300);
    h.update(run(9), 1400);
    const before = lines();
    vi.spyOn(HTMLElement.prototype, 'scrollTo').mockImplementation(() => undefined);

    act(() => h.button()?.click());
    expect(lines()).toBeLessThan(before);
  });

  it('stays on screen when an older history page is prepended', () => {
    const h = setup(stateOf(notice(2, 'two'), notice(3, 'three')));
    h.scrollTo(300);
    expect(h.button()).not.toBeNull();

    const prepended = mergeHistory(stateOf(notice(2, 'two'), notice(3, 'three')), [
      notice(1, 'one'),
    ]);
    h.update(prepended, 1600);

    expect(h.button()).not.toBeNull();
    // A page that lands above the reader is not something they missed.
    expect(h.button()?.textContent).toBe('');
  });
});

/**
 * The count is of rows, as the level draws them: at Simple a burst of steps of
 * one kind is one row, however many there are.
 */
describe('what back to latest counts', () => {
  /** Each block in its own commit, the way the socket delivers them. */
  const arrive = (
    h: ReturnType<typeof setup>,
    start: TimelineState,
    events: SessionEvent[],
  ): TimelineState => {
    let state = start;
    let height = scrollHeight;
    for (const event of events) {
      state = applyEvent(state, event);
      height += 200;
      h.update(state, height);
    }
    return state;
  };

  const burst = (from: number, to: number): SessionEvent[] =>
    Array.from({ length: to - from + 1 }, (_, i) => toolCall(from + i));

  it('counts a row of steps once at Simple, however many join it', () => {
    useSettings.setState({ timelineDetail: 'simple' });
    const start = stateOf(notice(1, 'one'));
    const h = setup(start);
    h.scrollTo(300);
    expect(h.button()).not.toBeNull();

    const state = arrive(h, start, burst(2, 6));
    expect(steps()).toEqual(['Read file-2.ts and 4 more files']);
    expect(h.button()).toHaveTextContent('1 new');

    arrive(h, state, [notice(7, 'two')]);
    expect(h.button()).toHaveTextContent('2 new');
  });

  it('counts a stop at the usage limit once at Simple, whatever is said of it', () => {
    useSettings.setState({ timelineDetail: 'simple' });
    const events = numbered({ ...notice(1, 'one') }, wentWrong(CLAUDE_WORDS), endedAtLimit(), scheduled());
    const start = stateOf(...events.slice(0, 1));
    const h = setup(start);
    h.scrollTo(300);

    arrive(h, start, events.slice(1));
    expect(steps()).toEqual([expect.stringMatching(/^Out of quota, back at /)]);
    expect(h.button()).toHaveTextContent('1 new');
  });

  it('counts one per block at Detailed', () => {
    const start = stateOf(notice(1, 'one'));
    const h = setup(start);
    h.scrollTo(300);

    arrive(h, start, burst(2, 4));
    expect(steps()).toEqual(['Read file-2.ts', 'Read file-3.ts', 'Read file-4.ts']);
    expect(h.button()).toHaveTextContent('3 new');
  });

  it('counts nothing for another agent’s words either (A34)', () => {
    useSettings.setState({ timelineDetail: 'simple' });
    const start = stateOf(notice(1, 'one'));
    const h = setup(start);
    h.scrollTo(300);

    const state = arrive(h, start, [agentMessage(2), agentMessage(3)]);
    expect(document.querySelectorAll('.agent-message')).toHaveLength(0);
    expect(h.button()?.textContent).toBe('');

    // What is written to the reader still counts.
    arrive(h, state, [notice(4, 'two')]);
    expect(h.button()).toHaveTextContent('1 new');
  });

  it('counts one per block for them at Detailed', () => {
    const start = stateOf(notice(1, 'one'));
    const h = setup(start);
    h.scrollTo(300);

    arrive(h, start, [agentMessage(2), agentMessage(3)]);
    expect(document.querySelectorAll('.agent-message')).toHaveLength(2);
    expect(h.button()).toHaveTextContent('2 new');
  });

  it('starts the count again when the level changes', () => {
    useSettings.setState({ timelineDetail: 'simple' });
    const h = setup(stateOf(notice(1, 'one')));
    h.scrollTo(300);
    h.update(stateOf(notice(1, 'one'), notice(2, 'two')), 1200);
    expect(h.button()).toHaveTextContent('1 new');

    act(() => useSettings.setState({ timelineDetail: 'detailed' }));
    expect(h.button()?.textContent).toBe('');
  });
});

/**
 * At Simple the step an agent is at is told on the line under the rows. While
 * its computer is offline nobody knows how the step is doing, and it has a row
 * of its own: the transcript grows and shrinks, and nothing came.
 */
describe('a computer that goes offline in the middle of a step', () => {
  const start = (): TimelineState =>
    timelineOf(tool('r1', 'read', 'a.py'), tool('s1', 'shell', 'pytest', { status: 'running', started_at: 5000 }));

  beforeEach(() => {
    stubResizeObserver();
    useSettings.setState({ timelineDetail: 'simple' });
    conversation({ state: 'running', turn: { turn_id: 't', started_at: 1500 } });
  });

  it('keeps a reader at the end there, as it goes and as it comes back', () => {
    const h = setup(start());
    h.scrollTo(600);
    expect(steps()).toEqual(['Read a.py']);

    computer(false);
    laidOut(h.scroller, 1034);
    expect(steps()).toHaveLength(2);
    expect(h.scroller.scrollTop).toBe(1034);

    computer(true);
    laidOut(h.scroller, 1000);
    expect(steps()).toEqual(['Read a.py']);
    expect(h.scroller.scrollTop).toBe(1000);
    expect(h.button()).toBeNull();
  });

  it('leaves a reader further up there and counts neither, only the step once it is done', () => {
    const h = setup(start());
    h.scrollTo(300);

    computer(false);
    laidOut(h.scroller, 1034);
    expect(steps()).toHaveLength(2);
    expect(h.scroller.scrollTop).toBe(300);
    expect(h.button()?.textContent).toBe('');

    computer(true);
    laidOut(h.scroller, 1000);
    expect(steps()).toEqual(['Read a.py']);
    expect(h.scroller.scrollTop).toBe(300);
    expect(h.button()?.textContent).toBe('');

    const done = { seq: 3, ts: 9000, ...tool('s1', 'shell', 'pytest') } as unknown as SessionEvent;
    h.update(applyEvent(start(), done), 1034);
    expect(steps()).toHaveLength(2);
    expect(h.button()).toHaveTextContent('1 new');
  });
});

/** Whoever opens something at the end reads on from what they pressed, wherever the end is then. */
describe('what a reader opens at the end', () => {
  const output = Array.from({ length: 30 }, (_, i) => `line ${i + 1}`).join('\n');
  let asked: FrameRequestCallback[] = [];

  /** The next frame: whoever asked for it is called, and then the rows are laid out. */
  const frame = (scroller: HTMLElement, height: number) => {
    scrollHeight = height;
    act(() => asked.splice(0).forEach((callback) => callback(0)));
    laidOut(scroller, height);
  };

  const press = (name: string | RegExp) => userEvent.setup().click(screen.getByRole('button', { name }));

  beforeEach(() => {
    asked = [];
    stubResizeObserver();
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => asked.push(callback));
    useSettings.setState({ timelineDetail: 'simple' });
  });

  it('does not take them down with it, be it a step or the rest of a long output', async () => {
    const h = setup(timelineOf(tool('r1', 'read', 'a.py', { output })));
    h.scrollTo(600);
    await press('Read a.py');
    frame(h.scroller, 1400);
    expect(h.scroller.scrollTop).toBe(600);

    // They read on to the end, where there is more to have.
    h.scrollTo(1000);
    await press(/30/);
    frame(h.scroller, 1700);
    expect(screen.getByText(/line 30/)).toBeInTheDocument();
    expect(h.scroller.scrollTop).toBe(1000);
  });

  it('does not take them down when the parts their device left out come (A60)', async () => {
    let come = () => {};
    const brief = timelineOf(tool('r1', 'read', 'a.py', { output_truncated: true }));
    const h = setup(brief, () => new Promise((resolve) => { come = resolve; }));
    h.scrollTo(600);
    await press('Read a.py');
    frame(h.scroller, 1080);
    h.scrollTo(680);

    const whole = { seq: 1, ts: 1000, ...tool('r1', 'read', 'a.py', { output }) } as unknown as SessionEvent;
    h.update(replaceBlock(brief, whole), 1500);
    await act(async () => come());
    frame(h.scroller, 1500);
    expect(screen.getByText(/^line 1 line 2 /)).toBeInTheDocument();
    expect(h.scroller.scrollTop).toBe(680);
  });
});

/**
 * A35 — what a session the usage limit stopped draws in the transcript, and
 * what it deliberately does not (`docs/DESIGN.md` § "Paused by the usage
 * limit"). The Simple level says it in one line (`limitRow.test.tsx`).
 */
describe('a session the usage limit stopped', () => {
  const limitEnd = (seq: number, resetsAt: number | null): SessionEvent =>
    ({
      seq,
      ts: 4_000 + seq,
      kind: 'turn_completed',
      turn_id: 'limit-turn',
      stop_reason: 'error',
      duration_ms: 1_200,
      limit: { window_minutes: 300, resets_at: resetsAt },
    }) as SessionEvent;

  const resume = (seq: number, partial: Record<string, unknown>): SessionEvent =>
    ({ seq, ts: 5_000 + seq, kind: 'resume', ...partial }) as SessionEvent;

  const at = (h: number, m: number): number => new Date(2026, 8, 17, h, m).getTime();

  it('closes the turn at the usage limit and says when it resets', () => {
    setup(stateOf(limitEnd(1, at(15, 50))));
    expect(screen.getByText(/Ended at the usage limit/)).toHaveTextContent('resets');
  });

  it('says only that it ended when the vendor named no time', () => {
    setup(stateOf(limitEnd(1, null)));
    expect(screen.getByText('Ended at the usage limit')).toBeInTheDocument();
  });

  it("draws the device's steps in the notice voice", () => {
    setup(
      stateOf(
        resume(1, { status: 'scheduled', at: at(15, 50), estimated: false }),
        resume(2, { status: 'rescheduled', at: at(16, 20) }),
        resume(3, { status: 'cancelled', reason: 'you sent a message' }),
        resume(4, { status: 'dropped', reason: 'the terminal was closed' }),
      ),
    );

    expect(screen.getByText(/Resume scheduled for/)).toBeInTheDocument();
    expect(screen.getByText(/Resume moved to/)).toBeInTheDocument();
    expect(screen.getByText('Resume cancelled · you sent a message')).toBeInTheDocument();
    expect(screen.getByText('Not resumed · the terminal was closed')).toBeInTheDocument();
  });

  it('draws nothing at all for the moment of resuming', () => {
    const state = stateOf(resume(1, { status: 'fired' }));
    setup(state);

    // Not a row, and not a block the reducer is holding on to either.
    expect(state.order).toHaveLength(0);
    expect(document.querySelectorAll('.notice')).toHaveLength(0);
  });

  it('says it in one line at the Simple level, before the message sent for the person', () => {
    useSettings.setState({ timelineDetail: 'simple' });
    setup(
      stateOf(
        limitEnd(1, at(15, 50)),
        resume(2, { status: 'scheduled', at: at(15, 50) }),
        {
          seq: 3,
          ts: 6_000,
          kind: 'user_message',
          block_id: 'u-resume',
          source: 'resume',
          text: 'The usage limit has reset. Continue where you left off.',
        } as SessionEvent,
      ),
    );

    expect(screen.getByRole('button', { name: /^Out of quota, back at / })).toBeInTheDocument();
    expect(document.querySelectorAll('.notice')).toHaveLength(0);
    expect(screen.getByText('Sent for you after the limit reset')).toBeInTheDocument();
  });
});

/**
 * `docs/DESIGN.md` § "When the history cannot be read": a read that is pending
 * or has failed never says the conversation is empty. It says what happened,
 * with a Retry; "No messages yet" is for a read that succeeded and found none.
 */
describe('a conversation that is not read yet', () => {
  function show(overrides: Partial<Parameters<typeof Timeline>[0]> = {}) {
    const onRetry = vi.fn();
    render(
      <Timeline
        sessionKey="dev/ses"
        current={false}
        pagesAsked={0}
        timeline={emptyTimeline()}
        historyLoading={false}
        historyHasMore
        historyLoaded={false}
        repairing={false}
        error={null}
        onRetry={onRetry}
        onOpenFull={vi.fn().mockResolvedValue(undefined)}
        onApprove={vi.fn().mockResolvedValue(undefined)}
        onAnswer={vi.fn().mockResolvedValue(undefined)}
        onLoadOlder={vi.fn()}
        footer={<p>footer</p>}
        {...overrides}
      />,
    );
    return { onRetry };
  }

  const NO_MESSAGES = en.chat.emptyTimeline;

  it('says nothing is known while the first read has not come back', () => {
    show();
    expect(screen.queryByText(NO_MESSAGES)).toBeNull();
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('says that older messages are being read only over newer ones', () => {
    show({ historyLoading: true });
    expect(screen.queryByText(en.chat.loadingHistory)).toBeNull();
    expect(screen.queryByText(NO_MESSAGES)).toBeNull();
    cleanup();

    show({ historyLoading: true, historyLoaded: true, timeline: stateOf(notice(1, 'a newer one')) });
    const reading = screen.getByText(en.chat.loadingHistory);
    const newer = screen.getByText('a newer one');
    expect(reading.compareDocumentPosition(newer)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it('says there are no messages once a read has succeeded and found none', () => {
    show({ historyHasMore: false, historyLoaded: true });
    expect(screen.getByText(NO_MESSAGES)).toBeInTheDocument();
  });

  it('asks nobody to begin while the computer is offline, and does again once it is back', () => {
    show({ historyHasMore: false, historyLoaded: true });

    computer(false);
    expect(screen.queryByText(NO_MESSAGES)).toBeNull();
    // Which it is, the last line says.
    expect(screen.getByText('footer')).toBeInTheDocument();

    computer(true);
    expect(screen.getByText(NO_MESSAGES)).toBeInTheDocument();
  });

  it('does not say so over a message that was just sent', () => {
    const sent = { id: 'send-1', text: 'the first one', attachments: [], at: 1 };
    show({ historyHasMore: false, historyLoaded: true, timeline: addOptimistic(emptyTimeline(), sent) });
    expect(screen.getByText('the first one')).toBeInTheDocument();
    expect(screen.queryByText(NO_MESSAGES)).toBeNull();
  });

  it('says nothing is known while a repair is under way, though the first read succeeded', () => {
    show({ historyHasMore: false, historyLoaded: true, repairing: true });
    expect(screen.queryByText(NO_MESSAGES)).toBeNull();
  });

  it('says why a read failed instead, with a Retry that asks again', async () => {
    const { onRetry } = show({ error: en.errors.deviceOffline });

    expect(screen.getByRole('status')).toHaveTextContent(en.errors.deviceOffline);
    expect(screen.queryByText(NO_MESSAGES)).toBeNull();

    await userEvent.setup().click(screen.getByRole('button', { name: en.common.retry }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('never says "No messages yet" next to a failure, even for a conversation read before', () => {
    show({ historyLoaded: true, historyHasMore: false, error: en.errors.timeout });
    expect(screen.queryByText(NO_MESSAGES)).toBeNull();
    expect(screen.getByRole('status')).toHaveTextContent(en.errors.timeout);
  });

  it('puts a failure after the rows it is about and before the footer', () => {
    show({
      timeline: stateOf(notice(1, 'a row of the transcript')),
      historyLoaded: true,
      error: en.errors.historyFailed,
    });

    const row = screen.getByText('a row of the transcript');
    const failure = screen.getByRole('status');
    const footer = screen.getByText('footer');
    expect(row.compareDocumentPosition(failure) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(failure.compareDocumentPosition(footer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('leaves the footer out where a failure has no rows over it, though the first read succeeded', () => {
    const empty = { historyLoaded: true, historyHasMore: false, error: en.errors.historyFailed };
    show(empty);
    expect(screen.queryByText('footer')).toBeNull();
    cleanup();

    // What was just said is a row like any other.
    const sent = { id: 'send-1', text: 'the first one', attachments: [], at: 1 };
    show({ ...empty, timeline: addOptimistic(emptyTimeline(), sent) });
    expect(screen.getByText('footer')).toBeInTheDocument();
  });
});
