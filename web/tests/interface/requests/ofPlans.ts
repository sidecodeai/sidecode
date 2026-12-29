/** Plans Claude Code wants approved. */
import type { ApprovalEvent, ApprovalOption } from '../../../src/protocol/types';
import { asks, type Fields, type Question } from './approval';

const OPTIONS: ApprovalOption[] = [
  { id: 'plan_accept_edits', label: 'Yes, auto-accept edits', style: 'primary' },
  { id: 'plan_manual', label: 'Yes, manually approve edits', style: 'secondary' },
  { id: 'plan_keep', label: 'No, keep planning', style: 'danger' },
];

const PLAN = '# Add retries\n\n- Wrap the client\n- Add tests\n';

const plan = (name: string, text: string, fields: Fields = {}): Question =>
  asks(name, {
    tool: 'ExitPlanMode',
    tool_kind: 'other',
    title: 'Plan ready: Add retries',
    approval_kind: 'plan',
    input: { plan: text },
    ...fields,
  });

const titles = [
  plan('a plan that opens with its title, and what can be done about it', PLAN, { options: OPTIONS }),
  plan('a title the plan does not open with', 'Wrap the client in a retry loop.'),
  plan('a title without the words of the device before it', 'Wrap the client in a retry loop.', { title: 'Add retries' }),
  plan('a plan without a title', 'Wrap the client in a retry loop.', { title: 'Plan ready' }),
  plan('a title the device cut in the middle of the line', '# Keep every clock in step, however far it drifts\n', {
    title: 'Plan ready: Keep every clock in step, however ',
  }),
  plan('a title behind the marks of Markdown', '---\n**Goal** keep it up', { title: 'Plan ready: Goal** keep it up' }),
  plan('a plan that did not arrive', '', { input: {} }),
];

const lines = (count: number, line: string): string => Array.from({ length: count }, () => line).join('\n');

/** A letter of the card's own size is one wide, and 96 of them fill a line. */
const lengths = [
  plan('fourteen lines are not long yet', lines(14, '- a step')),
  plan('fifteen lines are long', lines(15, '- a step')),
  plan('a line that is full is one line', lines(8, 'a'.repeat(96))),
  plan('a line of one letter more is two', lines(8, 'a'.repeat(97))),
  plan('a Chinese letter is two wide: 48 are one line', lines(8, '步'.repeat(48))),
  plan('a Chinese letter is two wide: 49 are two lines', lines(8, '步'.repeat(49))),
];

const offered = [
  plan('a plan the device cut can only be made shorter', '# Add retries\n\n…[truncated]', {
    plan_truncated: true,
    options: [
      { id: 'plan_shorten', label: 'Ask for a shorter plan', style: 'primary' },
      { id: 'plan_keep', label: 'No, keep planning', style: 'danger' },
    ],
  }),
  plan('an option nobody here knows has the words of the device', PLAN, {
    options: [{ id: 'plan_auto', label: 'Yes, and use auto mode', style: 'secondary' }],
  }),
];

const settled = (name: string, decision: ApprovalEvent['decision'], fields: Fields = {}): Question =>
  plan(name, PLAN, { status: 'resolved', options: OPTIONS, decision, ...fields });

const endings = [
  settled('approved, edits and all', { option_id: 'plan_accept_edits', by: 'remote' }),
  settled('approved, but for the edits', { option_id: 'plan_manual', by: 'remote' }),
  settled('sent back', { option_id: 'plan_keep', by: 'remote' }),
  settled(
    'sent back to be shorter',
    { option_id: 'plan_shorten', by: 'remote' },
    { options: [{ id: 'plan_shorten', label: 'Ask for a shorter plan', style: 'primary' }] },
  ),
  settled('approved in the terminal', { option_id: 'plan_manual', by: 'terminal' }),
  settled('answered in the terminal, by a device that does not know how', { option_id: 'elsewhere', by: 'terminal' }),
  settled(
    'answered with an option nobody here knows',
    { option_id: 'plan_auto', by: 'remote' },
    { options: [{ id: 'plan_auto', label: 'Yes, and use auto mode', style: 'secondary' }] },
  ),
  settled('no longer needed, and without a title', undefined, { status: 'expired', title: 'Plan ready' }),
];

export const ofPlans: readonly Question[] = [...titles, ...lengths, ...offered, ...endings];
