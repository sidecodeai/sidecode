/**
 * What the mock's approvals offer. A device writes its buttons' names in
 * English, always the same ones, and the web has the Chinese for each; a name
 * the mock made up would stay English there, as no real one does.
 */
import { describe, expect, it } from 'vitest';
import { endsTheTurn } from '../mock/approvalOptions';
import * as fixtures from '../mock/fixtures';
import { askingHistory, askingSessions } from '../mock/requests';
import { codexSharedTurn, sharedTurn, turnScript, type Step } from '../mock/script';
import type { ApprovalEvent, SessionEvent } from '../src/protocol/types';
import { stringTables } from '../src/strings';

const asked = (events: readonly SessionEvent[]): ApprovalEvent[] =>
  events.flatMap((event) => (event.kind === 'approval' ? [event] : []));

const played = (steps: readonly Step[]): SessionEvent[] => steps.map(({ event }, index) => event(index + 1, 0));

const APPROVALS: [string, ApprovalEvent[]][] = [
  [
    'the fixtures',
    asked(
      [...fixtures.sessions, ...fixtures.offlineSessions].flatMap(({ session_id }) =>
        fixtures.historyFor(session_id),
      ),
    ),
  ],
  [
    'the requests that reach further than their title',
    asked(askingSessions.flatMap(({ session_id }) => askingHistory(session_id) ?? [])),
  ],
  [
    'the scripted turns',
    asked([
      ...played(turnScript({ text: 'Go' }, 'run-1')),
      ...played(sharedTurn('Go', 'n1', true)),
      ...played(codexSharedTurn('Go', 'n1', { turnId: 't1', steered: false, withApproval: true })),
    ]),
  ],
];

describe('the approvals of the mock gateway', () => {
  it.each(APPROVALS)('offer only what a device does, in %s', (_, approvals) => {
    const known = Object.keys(stringTables['zh-Hans'].labels.option);

    expect(approvals.length).toBeGreaterThan(0);
    for (const { title, options } of approvals) {
      expect(known, title).toEqual(expect.arrayContaining(options.map(({ label }) => label)));
      expect(options.at(0)?.style, title).toBe('primary');
      // Codex goes on after its no: it can be told to stop there and then.
      expect(options.findLast((option) => !endsTheTurn(option))?.style, title).toBe('danger');
    }
  });
});
