/**
 * The requests the demo waits at that reach further than the line that names them. Whoever looks
 * through it has one of each kind to see, and a decision on one does what it does on a device
 * while another waits beside it.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { endsTheTurn } from '../mock/approvalOptions';
import { devices, historyFor, sessions } from '../mock/dataset';
import { waitsAtCard } from '../mock/leftOpen';
import { afterDecision, type Step } from '../mock/script';
import { ApprovalCard } from '../src/features/chat/blocks/ApprovalCard';
import type { ApprovalEvent, SessionEvent } from '../src/protocol/types';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';

const asks = (sessionId: string): ApprovalEvent[] =>
  historyFor(sessionId).filter((event): event is ApprovalEvent => event.kind === 'approval');

const [access, folder] = asks('ses-asks-codex') as [ApprovalEvent, ApprovalEvent];
const [sandbox, tool] = asks('ses-asks-claude') as [ApprovalEvent, ApprovalEvent];

describe('what the demo asks for beyond the title of a request', () => {
  beforeEach(() => {
    useDevices.setState({ devices, loaded: true });
    useSessions.setState({
      sessions: Object.fromEntries(sessions.map((one) => [`${one.device_id}/${one.session_id}`, one])),
    });
  });

  it.each(['ses-asks-codex', 'ses-asks-claude'])('waits in %s, which is listed as waiting', (sessionId) => {
    expect(sessions.find(({ session_id }) => session_id === sessionId)).toMatchObject({
      device_id: 'dev-mac',
      state: 'needs_approval',
    });
    expect(asks(sessionId).map(({ status }) => status)).toEqual(['pending', 'pending']);
  });

  it.each([
    ['more access', 'ses-asks-codex', access, ['use the network', 'write to ~/Library/Caches/ms-playwright']],
    ['a folder beside a change', 'ses-asks-codex', folder, ['Also asks to write anywhere in ~/dev/remote-control/docs']],
    ['a command outside of the sandbox', 'ses-asks-claude', sandbox, ['Runs outside the sandbox']],
    ['a connected tool', 'ses-asks-claude', tool, ['Seen twice this week', 'notify_assignees']],
  ])('is said on the card without a press: %s', (_, sessionId, event, said) => {
    render(<ApprovalCard event={event} sessionKey={`dev-mac/${sessionId}`} onDecide={vi.fn()} />);
    const card = screen.getByRole('group', { name: /^(Codex|Claude Code) / });
    for (const words of said) expect(card).toHaveTextContent(words);
    expect(screen.queryByRole('button', { name: 'Details' })).not.toBeInTheDocument();
  });
});

describe('a decision on one of two requests', () => {
  const played = (steps: readonly Step[]): SessionEvent[] => steps.map(({ event }, index) => event(index, 5_000));
  const allowed = (event: ApprovalEvent): SessionEvent => ({
    ...event,
    status: 'resolved',
    decision: { option_id: 'accept', by: 'remote' },
  });

  it('leaves the turn waiting at the other', () => {
    const asked = historyFor('ses-asks-codex');
    expect(waitsAtCard([...asked, allowed(folder)])).toBe(true);
    expect(waitsAtCard([...asked, allowed(folder), allowed(access)])).toBe(false);
  });

  it('runs the call with its change, or nothing, and ends the turn only when it was the last', () => {
    const run = [{ status: 'running' }, { status: 'succeeded', diff: folder.diff }];
    expect(played(afterDecision(folder, 't1', true, true))).toMatchObject(run);
    expect(afterDecision(folder, 't1', false, true)).toEqual([]);
    expect(played(afterDecision(folder, 't1', true)).slice(-2)).toMatchObject([
      { kind: 'turn_completed', turn_id: 't1' },
      { kind: 'status', state: 'idle' },
    ]);
  });

  it('gives access without a call of its own', () => {
    expect(afterDecision(access, 't1', true, true)).toEqual([]);
  });

  it('ends the turn at once where Codex offers that', () => {
    expect(folder.options.filter(endsTheTurn).map(({ label }) => label)).toEqual(['Stop the turn']);
    expect([access, sandbox, tool].flatMap(({ options }) => options).some(endsTheTurn)).toBe(false);
  });
});
