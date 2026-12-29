/**
 * The line at the end of a transcript whose turn waits for the person. A card
 * that is the last thing drawn has just said so, and the line is left to who
 * listens; anywhere else it is drawn. `docs/DESIGN.md` § "The timeline".
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { StatusLine } from '../src/features/chat/StatusLine';
import { Timeline } from '../src/features/chat/Timeline';
import { useDevices } from '../src/stores/devices';
import { useSettings } from '../src/stores/settings';
import { addOptimistic, type TimelineState } from '../src/stores/timeline';
import type { Device, Session } from '../src/protocol/types';
import { asked, said, timelineOf, tool } from './timelineItems';

const scrollTo = HTMLElement.prototype.scrollTo;

beforeEach(() => {
  HTMLElement.prototype.scrollTo = () => undefined;
  useSettings.setState({ timelineDetail: 'simple', language: 'en' });
  useDevices.setState({ devices: [{ device_id: 'dev', name: 'mac-studio' } as Device] });
});

afterEach(() => {
  cleanup();
  HTMLElement.prototype.scrollTo = scrollTo;
  useDevices.setState({ devices: [] });
  useSettings.setState({ timelineDetail: 'simple' });
});

const waiting = { state: 'needs_approval', control: 'remote' } as const;

const approval = (more: Record<string, unknown> = {}): Record<string, unknown> => ({
  kind: 'approval',
  block_id: 'ap',
  request_id: 'q1',
  tool: 'Bash',
  tool_kind: 'shell',
  title: 'npm install',
  input: { command: 'npm install' },
  options: [{ id: 'allow', label: 'Allow', style: 'primary' }],
  status: 'pending',
  ...more,
});

const question = (more: Record<string, unknown> = {}): Record<string, unknown> => ({
  kind: 'question',
  block_id: 'qu',
  request_id: 'q2',
  questions: [{ id: 'a', prompt: 'Which branch?', options: [], multi: false, allow_text: true }],
  status: 'pending',
  ...more,
});

interface Shown {
  session?: Partial<Session>;
  online?: boolean;
  /** Why the conversation could not be read to its end. */
  error?: string;
}

function page(timeline: TimelineState, { session = waiting, online = true, error }: Shown = {}) {
  const footer = (
    <StatusLine
      session={{ session_id: 'ses', device_id: 'dev', agent: 'claude', turn: null, state_detail: null, ...session } as Session}
      deviceOnline={online}
      timeline={timeline}
    />
  );
  return (
    <Timeline
      sessionKey="dev/ses"
      current
      pagesAsked={1}
      timeline={timeline}
      historyLoading={false}
      historyHasMore
      historyLoaded
      repairing={false}
      error={error ?? null}
      onRetry={vi.fn()}
      onOpenFull={vi.fn()}
      onApprove={vi.fn()}
      onAnswer={vi.fn()}
      onLoadOlder={vi.fn()}
      footer={footer}
    />
  );
}

/** What the line shows, or null where none is drawn. */
function drawn(): string | null {
  const line = document.querySelector('.status-line');
  if (line === null) return null;
  return [...line.querySelectorAll('.status-words > :not(.sr-only)')].map((part) => part.textContent).join('');
}

/** The same words where only a screen reader has them. */
const heard = (): string | undefined =>
  document.querySelector('.timeline-inner > div > .sr-only > [aria-live="polite"]')?.textContent ?? undefined;

describe('under the card of a request', () => {
  it('is heard and not drawn while the card waits', () => {
    const { rerender } = render(page(timelineOf(asked('u1'), approval())));
    expect(screen.getByRole('button', { name: 'Allow' })).toBeInTheDocument();
    expect(drawn()).toBeNull();
    expect(heard()).toBe('Waiting for your OK');

    rerender(page(timelineOf(asked('u1'), question()), { session: { ...waiting, state: 'needs_input' } }));
    expect(drawn()).toBeNull();
    expect(heard()).toBe('Waiting for your answer');
  });

  it('changes the words that were there, which is what a screen reader reads out', () => {
    const work = timelineOf(asked('u1'), tool('t1', 'shell', 'npm install', { status: 'running' }));
    const { rerender } = render(page(work, { session: { state: 'running', control: 'remote' } }));
    const words = screen.getByText('Claude Code is working');

    rerender(page(timelineOf(asked('u1'), approval())));
    expect(words).toBeInTheDocument();
    expect(words).toHaveTextContent('Waiting for your OK');
  });

  it('is drawn again once the card is settled', () => {
    render(page(timelineOf(asked('u1'), approval({ status: 'resolved', decision: { option_id: 'allow', by: 'remote' } }))));
    expect(drawn()).toBe('Waiting for your OK');
  });

  it('is heard with who holds the session, where that is its terminal', () => {
    render(page(timelineOf(asked('u1'), approval()), { session: { ...waiting, control: 'terminal' } }));
    expect(drawn()).toBeNull();
    expect(heard()).toBe('Waiting for your OK · In use in its terminal');
  });

  it('is left out for a sub-agent’s card at either level', () => {
    const timeline = timelineOf(
      asked('u1'),
      tool('task', 'subagent', 'Audit clocks', { status: 'running' }),
      { ...tool('inner', 'read', 'clock.py'), parent_block_id: 'task' },
      approval({ parent_block_id: 'task' }),
    );
    for (const timelineDetail of ['simple', 'detailed'] as const) {
      useSettings.setState({ timelineDetail });
      const { unmount } = render(page(timeline));
      expect(screen.getByRole('button', { name: 'Allow' })).toBeInTheDocument();
      expect(drawn()).toBeNull();
      unmount();
    }
  });
});

describe('where no card says it', () => {
  it('is drawn for a request that has none', () => {
    render(page(timelineOf(asked('u1'), said('a1'))));
    expect(drawn()).toBe('Waiting for your OK');
    expect(heard()).toBeUndefined();
  });

  it('is drawn when something came after the card', () => {
    const { rerender } = render(page(timelineOf(asked('u1'), approval(), said('a1'))));
    expect(drawn()).toBe('Waiting for your OK');

    // What the person sends meanwhile has no place among the device's blocks yet.
    const sent = addOptimistic(timelineOf(asked('u1'), approval()), { id: 'mine', text: 'and hurry', attachments: [], at: 1 });
    rerender(page(sent));
    expect(drawn()).toBe('Waiting for your OK');

    rerender(page(timelineOf(asked('u1'), approval()), { error: 'The device did not answer.' }));
    expect(drawn()).toBe('Waiting for your OK');
  });

  it('is drawn for a device that is offline, which no card says', () => {
    render(page(timelineOf(asked('u1'), approval()), { online: false }));
    expect(drawn()).toBe('mac-studio is offline');
  });
});
