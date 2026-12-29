import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import { StatusLine } from '../src/features/chat/StatusLine';
import { foldSession } from '../src/stores/chatFold';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useSettings } from '../src/stores/settings';
import { applyEvents, emptyTimeline, type TimelineState } from '../src/stores/timeline';
import { zhHans } from '../src/strings.zh-Hans';
import type { Device, Session, SessionEvent } from '../src/protocol/types';
import { asked, said, thought, timelineOf, tool } from './timelineItems';

const NOW = 100_000;

const base: Session = {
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
  model: null,
  permission_mode: null,
  effort: null,
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};

/** At work on a turn that began a second after its message. */
const running: Partial<Session> = {
  state: 'running',
  turn: { turn_id: 't-1', started_at: 2000 },
};

interface Shown {
  online?: boolean;
  timeline?: TimelineState;
}

const line = (session: Partial<Session>, { online = true, timeline = emptyTimeline() }: Shown = {}) => (
  <StatusLine session={{ ...base, ...session }} deviceOnline={online} timeline={timeline} />
);

const show = (session: Partial<Session>, shown?: Shown) => render(line(session, shown));

/** What a screen reader has of it, drawn or not. */
const heard = (): string | null => document.querySelector('[aria-live="polite"]')?.textContent ?? null;

/** What the line shows, without what is only for a screen reader. */
function drawn(): string | null {
  const shown = document.querySelector('.status-line')?.cloneNode(true) as Element | undefined;
  for (const hidden of shown?.querySelectorAll('.sr-only') ?? []) hidden.remove();
  return shown?.textContent ?? null;
}

beforeEach(() => {
  vi.useFakeTimers({ now: NOW });
  useSettings.setState({ language: 'en' });
  useDevices.setState({ devices: [{ device_id: 'dev-1', name: 'mac-studio' } as Device] });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  useConnection.setState({ lostSince: null });
  useDevices.setState({ devices: [] });
  useSettings.setState({ language: 'en' });
});

describe('what the agent is doing', () => {
  it('names the step under way, and counts its own time', () => {
    const timeline = timelineOf(
      asked('u1'),
      // The title is the command's first line, which here does not say what it is.
      tool('t1', 'shell', 'cd web && \\', { input: { command: 'cd web && \\\n  npm test' }, status: 'running', started_at: NOW - 12_000 }),
    );
    show(running, { timeline });
    expect(drawn()).toBe('Running npm test12s');
    // The whole of it is there for whoever wants it.
    expect(document.querySelector('.status-step')).toHaveAttribute('title', 'cd web && \\\n  npm test');

    act(() => vi.advanceTimersByTime(60_000));
    expect(drawn()).toBe('Running npm test1m 12s');
  });

  it('counts no further than a connection that was lost, and is at the true time once it is back', () => {
    const timeline = timelineOf(asked('u1'), tool('t1', 'shell', 'npm test', { status: 'running', started_at: NOW - 12_000 }));
    show(running, { timeline });
    act(() => vi.advanceTimersByTime(3_000));
    act(() => useConnection.setState({ lostSince: Date.now() }));
    act(() => vi.advanceTimersByTime(60_000));
    expect(drawn()).toBe('Running npm test15s');

    act(() => useConnection.setState({ lostSince: null }));
    expect(drawn()).toBe('Running npm test1m 15s');
  });

  it('says what a command is for where the agent wrote that down', () => {
    const command = 'cd gateway && uv run pytest tests/auth';
    const input = { command, description: 'Run the full auth suite' };
    show(running, {
      timeline: timelineOf(asked('u1'), tool('t1', 'shell', command, { input, status: 'running', started_at: NOW - 12_000 })),
    });
    expect(drawn()).toBe('Run the full auth suite12s');
    expect(document.querySelector('.status-step')).toHaveAttribute('title', command);
  });

  it('says what it does in the interface language, and never translates the step', () => {
    useSettings.setState({ language: 'zh-Hans' });
    const timeline = timelineOf(asked('u1'), tool('t1', 'edit', 'auth/session.py', { status: 'running', started_at: NOW }));
    const { unmount } = show(running, { timeline });
    expect(drawn()).toBe('正在改 session.py');
    unmount();

    const input = { command: 'uv run pytest tests/auth', description: '跑一遍登录的测试' };
    show(running, { timeline: timelineOf(asked('u1'), tool('t1', 'shell', input.command, { input, status: 'running', started_at: NOW })) });
    expect(drawn()).toBe('正在跑一遍登录的测试');
  });

  it('says that it thinks and that it writes', () => {
    const thinking = timelineOf(asked('u1'), thought('th1', { done: false, ts: NOW - 3000 }));
    const { unmount } = show(running, { timeline: thinking });
    expect(drawn()).toBe('Thinking3s');
    unmount();

    show(running, { timeline: timelineOf(asked('u1'), said('a1', 'The cause', { done: false, ts: NOW - 2000 })) });
    expect(drawn()).toBe('Writing2s');
  });

  it('is thinking about the next step between two of them', () => {
    const timeline = timelineOf(asked('u1'), tool('t1', 'read', 'a.py', { ts: NOW - 5000 }));
    show(running, { timeline });
    expect(drawn()).toBe('Thinking5s');
  });

  it('names what a sub-agent was sent to do, not each step it takes there', () => {
    const timeline = timelineOf(
      asked('u1'),
      tool('task', 'subagent', 'Audit clocks', { status: 'running', started_at: NOW - 8000 }),
      { ...tool('inner', 'read', 'clock.py', { status: 'running' }), parent_block_id: 'task' },
    );
    show(running, { timeline });
    expect(drawn()).toBe('Delegating Audit clocks8s');
  });

  it('takes no step of an earlier turn for the one under way', () => {
    // A Stop left it without an end, and it says so for good.
    const timeline = timelineOf(
      asked('u0'),
      tool('old', 'shell', 'sleep 999', { status: 'running', started_at: 1500 }),
      asked('u1', 'again', { ts: NOW - 1000 }),
    );
    show({ ...running, turn: { turn_id: 't-2', started_at: NOW - 1000 } }, { timeline });
    expect(drawn()).toBe('Thinking1s');
  });

  it('says only that it is at work while the conversation is still unread', () => {
    show(running);
    expect(drawn()).toBe('Working');
  });

  it('is heard once, not with every step and every second', () => {
    const timeline = timelineOf(asked('u1'), tool('t1', 'shell', 'npm test', { status: 'running', started_at: NOW - 5000 }));
    show(running, { timeline });
    expect(heard()).toBe('Claude Code is working');
    act(() => vi.advanceTimersByTime(5000));
    expect(heard()).toBe('Claude Code is working');
  });

  /**
   * A35, §8 rule 17: a turn the device started once the usage limit reset reads
   * exactly as a turn this app started. Nothing about the line says a machine
   * sent it — the caption on the bubble above already does.
   */
  it('reads a turn a resume started the way it reads a remote one', () => {
    const started: SessionEvent = { seq: 43, ts: 3, kind: 'turn_started', turn_id: 'resumed-turn', trigger: 'resume' };
    const resumed = foldSession({ ...base, state: 'running' }, [started]);
    expect(resumed.turn?.turn_id).toBe('resumed-turn');

    show(resumed, { timeline: applyEvents(emptyTimeline(), [started]) });
    expect(drawn()).toBe('Working');
  });
});

describe('what keeps it from going on', () => {
  it('waits for an approval, for an answer, and says why it stopped', () => {
    const states: [Partial<Session>, string][] = [
      [{ state: 'needs_approval' }, 'Waiting for your OK'],
      [{ state: 'needs_input' }, 'Waiting for your answer'],
      [{ state: 'starting' }, 'Starting Claude Code'],
      [{ state: 'stopped' }, 'Stopped'],
      [{ state: 'error', state_detail: 'the CLI exited with 1' }, 'the CLI exited with 1'],
      [{ state: 'error', state_detail: null }, "Didn't finish"],
      [{ state: 'error', state_detail: '' }, "Didn't finish"],
    ];
    for (const [session, words] of states) {
      const { unmount } = show(session);
      expect(drawn()).toBe(words);
      expect(screen.getByText(words)).toHaveAttribute('aria-live', 'polite');
      unmount();
    }
  });

  it('names the device that is offline before anything else', () => {
    show({ control: 'terminal', state: 'running' }, { online: false });
    expect(drawn()).toBe('mac-studio is offline');
    expect(document.querySelector('.agent-disc')).toHaveAttribute('data-ring', 'none');
  });

  it('is not there when the session is at rest', () => {
    show({ state: 'idle' });
    expect(drawn()).toBeNull();
  });
});

/** The composer's field says it, right under this line. */
describe('a session its terminal holds (A7)', () => {
  it('is drawn no line at rest, and is heard to be in use there', () => {
    const { rerender } = show({ control: 'terminal', state: 'readonly' });
    expect(drawn()).toBeNull();
    expect(heard()).toBe('In use in its terminal');

    // The words change where they stand, which is what a screen reader reads out.
    const words = document.querySelector('[aria-live="polite"]');
    rerender(line({ control: 'terminal', state: 'running' }));
    expect(words).toBeInTheDocument();
    expect(words).toHaveTextContent('Claude Code is working · In use in its terminal');
  });

  it('is shown what is being done there, and no more', () => {
    const timeline = timelineOf(asked('u1'), tool('t1', 'read', 'a.py', { status: 'running', started_at: NOW - 5000 }));
    show({ control: 'terminal', state: 'running' }, { timeline });
    expect(drawn()).toBe('Reading a.py5s');
    expect(heard()).toBe('Claude Code is working · In use in its terminal');
  });

  it('is shown what is waited for there, and no more', () => {
    show({ control: 'terminal', state: 'needs_input' });
    expect(drawn()).toBe('Waiting for your answer');
    expect(heard()).toBe('Waiting for your answer · In use in its terminal');
  });

  it('is taken over from the composer, not from here', () => {
    for (const state of ['readonly', 'running', 'needs_approval'] as const) {
      const { unmount } = show({ control: 'terminal', state });
      expect(screen.queryByRole('button')).not.toBeInTheDocument();
      unmount();
    }
  });

  it('is heard in Chinese', () => {
    useSettings.setState({ language: 'zh-Hans' });
    show({ control: 'terminal', state: 'readonly' });
    expect(drawn()).toBeNull();
    expect(heard()).toBe(zhHans.steps.inTerminal);
  });
});
