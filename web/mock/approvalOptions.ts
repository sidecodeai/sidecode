/**
 * What an approval offers, under the ids and in the words the devices send
 * (`client/rc_client`). The web translates the labels it knows to be a
 * device's and shows any other as it is, so a wording of the mock's own would
 * stay English in the Chinese interface.
 */
import type { AgentId, ApprovalOption } from '../src/protocol/types';

const ALLOW: ApprovalOption = { id: 'allow', label: 'Allow', style: 'primary' };
const ALLOW_SESSION: ApprovalOption = {
  id: 'allow_session',
  label: 'Allow for this session',
  style: 'secondary',
};
const ALLOW_ALWAYS: ApprovalOption = {
  id: 'allow_always',
  label: 'Always allow commands like this',
  style: 'secondary',
};
const DENY: ApprovalOption = { id: 'deny', label: 'Deny', style: 'danger' };

/** Claude Code and pi in a session the device drives, and Codex for a command it can make no rule of. */
export const ONCE_OR_SESSION: ApprovalOption[] = [ALLOW, ALLOW_SESSION, DENY];

/** Codex on its shared daemon, for a command it could allow by a rule from then on (A11). */
export const ONCE_SESSION_OR_ALWAYS: ApprovalOption[] = [ALLOW, ALLOW_SESSION, ALLOW_ALWAYS, DENY];

/** Claude Code in a terminal, whose relay has no grant for a whole session (A10), and Antigravity everywhere. */
export const ONCE_ONLY: ApprovalOption[] = [ALLOW, DENY];

const DECLINE: ApprovalOption = { id: 'decline', label: 'Decline', style: 'danger' };
const STOP_THE_TURN: ApprovalOption = { id: 'cancel', label: 'Stop the turn', style: 'secondary' };

/** Codex in a process of its own, for a command or a patch. */
export const APPROVE_OR_STOP: ApprovalOption[] = [
  { id: 'accept', label: 'Approve', style: 'primary' },
  { id: 'acceptForSession', label: 'Approve for this session', style: 'secondary' },
  DECLINE,
  STOP_THE_TURN,
];

/** The same Codex, asking for access to more of the computer. */
export const GRANTS: ApprovalOption[] = [
  { id: 'accept', label: 'Grant for this turn', style: 'primary' },
  { id: 'acceptForSession', label: 'Grant for this session', style: 'secondary' },
  DECLINE,
];

/** Whether the turn is over with this decision, as it is with Stop. */
export const endsTheTurn = ({ id }: ApprovalOption): boolean => id === STOP_THE_TURN.id;

/** Grok Build, whose options come with ids and words of its own (A28). */
const YES_OR_NO: ApprovalOption[] = [
  { id: 'allow-once', label: 'Yes', style: 'primary' },
  { id: 'reject-once', label: 'No', style: 'danger' },
];

/** What an agent the device drives offers for a command that deletes something. */
export function optionsOf(agent: AgentId): ApprovalOption[] {
  if (agent === 'grok') return YES_OR_NO;
  return agent === 'antigravity' ? ONCE_ONLY : ONCE_OR_SESSION;
}
