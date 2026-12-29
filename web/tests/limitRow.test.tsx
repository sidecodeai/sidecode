/**
 * The line a stop at the usage limit is told in at Simple: its sentence, what it
 * opens to, and that someone who listens hears it once, in that sentence.
 * `docs/DESIGN.md` § "Paused by the usage limit".
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Timeline } from '../src/features/chat/Timeline';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { applyEvent, applyEvents, emptyTimeline, mergeHistory, type TimelineState } from '../src/stores/timeline';
import type { Device, Session, SessionEvent } from '../src/protocol/types';
import { at, CLAUDE_WORDS, endedAtLimit, resume, scheduled, wentWrong } from './limitStops';
import { asked, numbered, said, timelineOf } from './timelineItems';

const scrollTo = HTMLElement.prototype.scrollTo;

beforeEach(() => {
  HTMLElement.prototype.scrollTo = () => undefined;
  useSettings.setState({ timelineDetail: 'simple', language: 'en' });
  vi.useFakeTimers({ now: at(12, 0), shouldAdvanceTime: true });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  HTMLElement.prototype.scrollTo = scrollTo;
  useSessions.setState({ sessions: {} });
  useDevices.setState({ devices: [] });
  useSettings.setState({ timelineDetail: 'simple', language: 'en' });
});

function setup(initial: TimelineState) {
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
      onOpenFull={vi.fn(() => Promise.resolve())}
      onApprove={vi.fn(() => Promise.resolve())}
      onAnswer={vi.fn(() => Promise.resolve())}
      onLoadOlder={vi.fn()}
    />
  );
  const view = render(element(initial));
  return { update: (next: TimelineState) => view.rerender(element(next)) };
}

const STOP = [wentWrong(CLAUDE_WORDS, { code: 'rate_limit' }), endedAtLimit(), scheduled()];
const ORIGINALS = [`${CLAUDE_WORDS} rate_limit`, 'Ended at the usage limit · resets 3:49 PM', 'Resume scheduled for 3:50 PM'];

const line = () => screen.getByRole('button', { name: /^Out of quota/ });
const notices = () => [...document.querySelectorAll('.notice')].map((notice) => notice.textContent);

describe('the line of a stop at the usage limit', () => {
  it.each<[string, Record<string, unknown>[], string, string]>([
    ['when the device goes on', STOP, 'Out of quota, back at 3:50 PM', '额度用完，15:50 继续'],
    [
      'the time it was set to last',
      [...STOP, resume('rescheduled', { at: at(16, 20), estimated: false })],
      'Out of quota, back at 4:20 PM',
      '额度用完，16:20 继续',
    ],
    [
      'that the time is an estimate',
      [endedAtLimit({ resets_at: null }), scheduled({ estimated: true })],
      'Out of quota, back about 3:50 PM',
      '额度用完，约于 15:50 继续',
    ],
    ['when the limit resets, where nothing is set', STOP.slice(0, 2), 'Out of quota until 3:49 PM', '额度用完，15:49 恢复'],
    ['no more than that, where no time is known', [endedAtLimit({ resets_at: null })], 'Out of quota', '额度用完'],
  ])('says %s, in the words of the list of sessions', (_, events, english, chinese) => {
    for (const [language, words] of [['en', english], ['zh-Hans', chinese]] as const) {
      useSettings.setState({ language });
      setup(timelineOf(asked('u1'), ...events));
      expect(document.querySelector('.limit-line .hint-words')).toHaveTextContent(new RegExp(`^${words}$`));
      expect(notices()).toEqual([]);
      cleanup();
    }
  });

  it('opens to the lines it stands for, each as it was, with a press or a key', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    setup(timelineOf(asked('u1'), ...STOP));
    expect(line()).toHaveAttribute('aria-expanded', 'false');

    await user.click(line());
    expect(line()).toHaveAttribute('aria-expanded', 'true');
    expect(notices()).toEqual(ORIGINALS);

    await user.keyboard('{Enter}');
    expect(line()).toHaveAttribute('aria-expanded', 'false');
    expect(notices()).toEqual([]);
    await user.keyboard(' ');
    expect(notices()).toEqual(ORIGINALS);
  });

  it('is nothing to press where the end of the turn is all there is', () => {
    setup(timelineOf(asked('u1'), endedAtLimit()));
    expect(screen.getByText('Out of quota until 3:49 PM')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Out of quota/ })).toBeNull();
  });

  it('stays open as the rest comes in, from either end', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const events = numbered(asked('u1'), ...STOP, resume('rescheduled', { at: at(16, 20) }));
    // The page the conversation opened with begins between the error and the end.
    const newest = applyEvents(emptyTimeline(), events.slice(2, 4));
    const { update } = setup(newest);
    await user.click(line());
    expect(notices()).toEqual(ORIGINALS.slice(1));

    const moved = applyEvent(newest, events[4] as SessionEvent);
    update(moved);
    update(mergeHistory(moved, events.slice(0, 2)));
    expect(notices()).toEqual([...ORIGINALS, 'Resume moved to 4:20 PM']);
    expect(line()).toHaveTextContent('Out of quota, back at 4:20 PM');
  });

  it('stands where its first line did, for the reading position', () => {
    setup(timelineOf(asked('u1'), ...STOP));
    const rows = [...document.querySelectorAll<HTMLElement>('[data-row-seq]')];
    expect(rows.map(({ dataset }) => dataset.rowSeq)).toEqual(['1', '2']);
  });

  it('is not drawn at Detailed', () => {
    useSettings.setState({ timelineDetail: 'detailed' });
    setup(timelineOf(asked('u1'), ...STOP));
    expect(document.querySelector('.limit-line')).toBeNull();
    expect(notices()).toEqual(ORIGINALS);
  });
});

describe('what is heard of it', () => {
  /** What a screen reader is told to read out at once, now. */
  const heard = (): (string | null)[] =>
    [...document.querySelectorAll('[role="alert"], [aria-live="assertive"]')]
      .map((place) => place.textContent)
      .filter((words) => words !== '');
  const pass = (ms: number): void => {
    act(() => {
      vi.advanceTimersByTime(ms);
    });
  };

  const atWork = (): void => {
    useDevices.setState({ devices: [{ device_id: 'dev', online: true } as Device] });
    const session = { device_id: 'dev', state: 'running', turn: { turn_id: 'turn', started_at: 1500, trigger: 'remote' } };
    useSessions.setState({ sessions: { 'dev/ses': session as unknown as Session } });
  };

  /** The conversation as it is while the agent works, and a way to have more of it arrive. */
  function working() {
    atWork();
    let timeline = timelineOf(asked('u1'), said('a1'));
    const { update } = setup(timeline);
    return (event: Record<string, unknown>): void => {
      const seq = timeline.lastSeq + 1;
      timeline = applyEvent(timeline, { seq, ts: seq * 1000, ...event } as unknown as SessionEvent);
      update(timeline);
    };
  }

  it('is the sentence, once it is whole, and never the words of the vendor', () => {
    const arrives = working();
    arrives(wentWrong(CLAUDE_WORDS));
    // The device looks up when the limit resets before it ends the turn.
    pass(7000);
    expect(heard()).toEqual([]);
    arrives(endedAtLimit());
    expect(heard()).toEqual([]);
    arrives(scheduled());
    pass(1000);
    expect(heard()).toEqual(['Out of quota, back at 3:50 PM']);

    // It is heard once: not again for another time, and not by who comes to the end of the page later.
    arrives(resume('rescheduled', { at: at(16, 20) }));
    pass(2000);
    expect(heard()).toEqual(['Out of quota, back at 3:50 PM']);
    pass(60_000);
    expect(heard()).toEqual([]);
  });

  it('is the next stop too', () => {
    const arrives = working();
    for (const { stop, words } of [
      { stop: STOP, words: 'Out of quota, back at 3:50 PM' },
      { stop: [endedAtLimit(), resume('rescheduled', { at: at(20, 50) })], words: 'Out of quota, back at 8:50 PM' },
    ]) {
      stop.forEach(arrives);
      pass(1000);
      expect(heard()).toEqual([words]);
      arrives(asked(words, 'Continue where you left off.', { source: 'resume' }));
    }
  });

  it('is nothing for a stop that was there when the conversation opened, or that opens', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    setup(timelineOf(asked('u1'), ...STOP));
    pass(2000);
    expect(heard()).toEqual([]);
    await user.click(line());
    expect(notices()).toEqual(ORIGINALS);
    expect(heard()).toEqual([]);
  });

  it('is an error of another kind as before, at once or as soon as that is known', () => {
    const arrives = working();
    arrives(wentWrong('the connection was lost', { code: 'internal' }));
    expect(heard()).toEqual(['the connection was lost internal']);

    arrives(wentWrong('no space left on device'));
    expect(heard()).toHaveLength(1);
    arrives({ kind: 'turn_completed', turn_id: 'turn', stop_reason: 'error', duration_ms: 1 });
    expect(heard()).toEqual(['the connection was lost internal', 'no space left on device']);
  });

  it('is an error in the middle of a turn that goes on, after a while', () => {
    const arrives = working();
    arrives(wentWrong('no space left on device'));
    pass(15_000);
    expect(heard()).toEqual(['no space left on device']);
  });

  it('is every error at once at Detailed, which has no such line', () => {
    useSettings.setState({ timelineDetail: 'detailed' });
    const arrives = working();
    STOP.forEach(arrives);
    expect(heard()).toEqual([`${CLAUDE_WORDS} rate_limit`]);
    pass(2000);
    expect(heard()).toEqual([`${CLAUDE_WORDS} rate_limit`]);
  });
});
