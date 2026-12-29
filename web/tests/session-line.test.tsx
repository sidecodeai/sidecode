/**
 * One session in a list (`features/sessions/SessionLine.tsx`): its agent's mark in the ring of its
 * state, the title, the project and the time, and under them what it is doing or what it last
 * said. A screen reader hears the title, the state, where and when, and not the line that changes
 * every two seconds while a turn runs. What the lines say is `activityLine`'s, with tests of its
 * own; the row's menu, from More and from a right-click, is in tests/session-row-menu.test.tsx.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { SessionLine } from '../src/features/sessions/SessionLine';
import { useConnection } from '../src/stores/connection';
import { useDictationJobs } from '../src/stores/dictationJobs';
import { keyOf } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import type { Device, Session, SessionActivity } from '../src/protocol/types';
import { devices, sessions } from '../mock/fixtures';

const NOW = new Date(2026, 11, 23, 14, 0).getTime();
const MINUTE = 60_000;

const sample = sessions[0];
const device = devices.find((d) => d.device_id === sample?.device_id);
if (!sample || !device) throw new Error('the mock has no session');
const offline: Device = { ...device, online: false };

const session = (over: Partial<Session> = {}): Session => ({
  ...sample,
  title: 'Tidy the parser',
  cwd: '/Users/me/dev/orbit/gateway',
  state: 'idle',
  state_detail: null,
  control: 'remote',
  turn: null,
  resume: null,
  activity: null,
  updated_at: NOW - 6 * MINUTE,
  ...over,
});

const activity = (kind: SessionActivity['kind'], more: Partial<SessionActivity> = {}): SessionActivity => ({
  kind,
  at: NOW - MINUTE,
  ...more,
});

type LineProps = Parameters<typeof SessionLine>[0];

const line = (over: Partial<Session> = {}, props: Partial<LineProps> = {}) => (
  <ul>
    <SessionLine
      session={session(over)}
      device={device}
      now={NOW}
      unseen={false}
      onOpen={vi.fn()}
      {...props}
    />
  </ul>
);

const row = () => screen.getByRole('button', { name: /Tidy the parser/ });
const part = (name: string) => document.querySelector(`.session-item-${name}`);

beforeEach(() => useSettings.setState({ language: 'en' }));
afterEach(() => useSettings.setState({ language: 'en' }));

describe("a session's row", () => {
  it('says what it is, in which project and when, and what was said last', () => {
    render(line({ activity: activity('reply', { text: 'The parser reads all three forms' }) }));

    expect(part('title')).toHaveTextContent('Tidy the parser');
    expect(part('project')).toHaveTextContent('gateway');
    expect(part('time')).toHaveTextContent('6m');
    expect(part('words')).toHaveTextContent('The parser reads all three forms');
    expect(document.querySelector('.agent-disc')).toHaveAttribute('data-ring', 'none');
  });

  it('puts what waits for the person first, in the colour of its ring', () => {
    render(
      line({ state: 'needs_approval', activity: activity('ask', { text: 'reinstall the dependencies' }) }),
    );

    expect(part('lead')).toHaveTextContent('Needs your OK');
    expect(part('lead')).toHaveAttribute('data-tone', 'waiting');
    expect(part('words')).toHaveTextContent(/reinstall the dependencies$/);
    expect(document.querySelector('.agent-disc')).toHaveAttribute('data-ring', 'waiting');
  });

  it('says a failure the same way', () => {
    render(line({ activity: activity('failed', { text: 'the build broke' }) }));

    expect(part('lead')).toHaveTextContent("Didn't finish");
    expect(part('lead')).toHaveAttribute('data-tone', 'failed');
    expect(document.querySelector('.agent-disc')).toHaveAttribute('data-ring', 'failed');
  });

  it('counts how long it has been at work no further than a connection that was lost', () => {
    const working: Partial<Session> = {
      state: 'running',
      turn: { turn_id: 'trn-1', started_at: NOW - 4 * MINUTE },
    };
    const { rerender } = render(line(working));
    expect(part('words')).toHaveTextContent('Working · 4m');

    act(() => useConnection.setState({ lostSince: NOW }));
    rerender(line(working, { now: NOW + 5 * MINUTE }));
    expect(part('words')).toHaveTextContent('Working · 4m');
    // When it was last heard of is known all the same.
    expect(part('time')).toHaveTextContent('11m');

    act(() => useConnection.setState({ lostSince: null }));
    expect(part('words')).toHaveTextContent('Working · 9m');
  });

  it('opens its session', async () => {
    const onOpen = vi.fn();
    render(line({}, { onOpen }));

    await userEvent.click(row());

    expect(onOpen).toHaveBeenCalledWith(session());
  });

  it('says where it runs, in a list with room for the whole path', () => {
    const said = { activity: activity('reply', { text: 'Done' }) };
    const { rerender } = render(line(said));
    expect(part('path')).toBeNull();
    expect(row()).not.toHaveAttribute('title');

    rerender(line(said, { full: true }));
    expect(part('path')).toHaveTextContent('~/dev/orbit/gateway');
    expect(row()).toHaveAttribute('title', '~/dev/orbit/gateway');
    // The name says the project already.
    expect(row()).toHaveAccessibleName('Tidy the parser, idle, gateway, Claude Code, 6m');

    // A session with nothing to say says where it runs instead, and does not say it twice.
    rerender(line({}, { full: true }));
    expect(part('words')).toHaveTextContent('~/dev/orbit/gateway');
    expect(part('path')).toBeNull();
  });

  it('has More where anything can be done with its session, and Close before it in a list with room', () => {
    const beside = () =>
      screen
        .getAllByRole('button')
        .filter((button) => button !== row())
        .map((button) => button.getAttribute('aria-label'));
    const { rerender } = render(line());
    expect(beside()).toEqual([strings.a11y.openMenu]);

    rerender(line({}, { full: true }));
    expect(beside()).toEqual([strings.sessions.close, strings.a11y.openMenu]);

    // Nothing holds it any more, so there is nothing to close; a name can still be changed.
    rerender(line({ control: 'none' }, { full: true, onRename: vi.fn() }));
    expect(beside()).toEqual([strings.a11y.openMenu]);

    rerender(line({ control: 'none' }, { full: true }));
    expect(beside()).toEqual([]);
  });

  it('is the current page while its conversation is beside the list', () => {
    const { rerender } = render(line());
    expect(row()).not.toHaveAttribute('aria-current');

    rerender(line({}, { selected: true }));
    expect(row()).toHaveAttribute('aria-current', 'page');
  });
});

describe('what a screen reader hears', () => {
  it('is the title, the state, where and when, whatever the agent is at', () => {
    const working = (step: SessionActivity) => line({ state: 'running', activity: step });
    const { rerender } = render(working(activity('step', { tool_kind: 'shell', text: 'pytest' })));
    expect(part('words')).toHaveTextContent('Running pytest');
    expect(row()).toHaveAccessibleName('Tidy the parser, Working, gateway, Claude Code, 6m');

    rerender(working(activity('step', { tool_kind: 'read', text: 'session.py' })));
    expect(part('words')).toHaveTextContent('Reading session.py');
    expect(row()).toHaveAccessibleName('Tidy the parser, Working, gateway, Claude Code, 6m');

    // Nothing on the row speaks up by itself.
    expect(document.querySelector('[aria-live], [role="status"], [role="alert"]')).toBeNull();
  });

  it.each<[string, Partial<Session>, string]>([
    ['at rest', {}, 'idle'],
    ['held by its terminal', { state: 'readonly', control: 'terminal' }, 'terminal'],
    ['waiting for an answer', { state: 'needs_input' }, 'Needs your answer'],
    ['failed', { state: 'error' }, "Didn't finish"],
    ['failed, and at rest since', { activity: activity('failed') }, "Didn't finish"],
    ['out of quota', { activity: activity('limit') }, 'Out of quota'],
  ])('says how a session %s is', (_, over, state) => {
    render(line(over));

    expect(row()).toHaveAccessibleName(`Tidy the parser, ${state}, gateway, Claude Code, 6m`);
  });

  it('says a device that is offline instead of what it last reported', () => {
    render(line({ state: 'running' }, { device: offline }));

    expect(row()).toHaveAccessibleName('Tidy the parser, offline, gateway, Claude Code, 6m');
    expect(document.querySelector('.agent-disc')).toHaveAttribute('data-faded', 'true');
    expect(document.querySelector('.agent-disc')).toHaveAttribute('data-ring', 'none');
  });

  it('names a session nobody has named', () => {
    render(line({ title: '' }));

    expect(screen.getAllByRole('button')[0]).toHaveAccessibleName(
      `${strings.sessions.untitled}, idle, gateway, Claude Code, 6m`,
    );
  });

  it('adds the label of a dictation that runs on to the name, at the end of the second line', () => {
    const key = keyOf(session());
    render(line());
    act(() => {
      useDictationJobs
        .getState()
        .handoff(key, { base: '', applied: '', plan: null, mode: 'live', editTs: null });
    });

    expect(part('now')).toHaveTextContent(/Transcribing…$/);
    expect(row()).toHaveAccessibleName(
      `Tidy the parser, idle, gateway, Claude Code, 6m ${strings.voice.rowTranscribing}`,
    );
    act(() => useDictationJobs.getState().reset());
  });

  it('hears "not yet opened" after the name of a result nobody has seen', () => {
    const { rerender } = render(line());
    expect(row()).not.toHaveAttribute('aria-describedby');
    expect(document.querySelector('.unseen-dot')).toBeNull();

    rerender(line({}, { unseen: true }));
    expect(row()).toHaveAccessibleDescription('not yet opened');
    expect(row()).not.toHaveAccessibleName(/not yet opened/);
    expect(part('now')).toContainElement(document.querySelector('.unseen-dot'));
  });

  it('is in Chinese when the interface is', () => {
    useSettings.setState({ language: 'zh-Hans' });
    render(line({ state: 'needs_approval' }));

    expect(row()).toHaveAccessibleName('Tidy the parser, 等你批准, gateway, Claude Code, 6 分钟');
  });
});
