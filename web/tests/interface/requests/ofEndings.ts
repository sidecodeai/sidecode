/** What can be done about a request, and what is told of it once somebody or something has. */
import type { ApprovalEvent, ApprovalOption } from '../../../src/protocol/types';
import { asks, type Fields, type Question } from './approval';

type By = NonNullable<ApprovalEvent['decision']>['by'];

const OPTIONS: ApprovalOption[] = [
  { id: 'deny', label: 'Deny', style: 'danger' },
  { id: 'allow_always', label: 'Always allow commands like this', style: 'secondary' },
  { id: 'allow', label: 'Allow', style: 'primary' },
];

const offered = [
  asks('the way to accept comes first and the way to refuse last, and the others keep their order', {
    options: [...OPTIONS, { id: 'session', label: 'For this session', style: 'secondary' }],
  }),
  asks('an option nobody here knows has the words of the device', {
    options: [
      { id: 'folder', label: 'Allow the whole folder', style: 'secondary' },
      { id: 'reject-once', label: 'No', style: 'danger' },
    ],
  }),
];

const settled = (name: string, option_id: string, by: By, options: ApprovalOption[] = OPTIONS): Question =>
  asks(name, { status: 'resolved', options, decision: { option_id, by } });

const answered = [
  settled('allowed, which says it all', 'allow', 'remote'),
  settled('allowed, and more than this once', 'allow_always', 'remote'),
  settled('refused, which says it all', 'deny', 'remote'),
  settled('refused in the terminal', 'deny', 'terminal'),
  settled('answered in the terminal, by a device that does not know how', 'elsewhere', 'terminal'),
  settled('allowed by a rule', 'allow', 'policy'),
  settled('answered with an option the request does not list', 'something_new', 'remote'),
  asks('settled by a device that does not say how', { status: 'resolved', options: OPTIONS }),
  asks('no longer needed', { status: 'expired', options: OPTIONS }),
];

/** One option, taken by the person. Its look is no proof of what it does, so it is always the same here. */
const taken = (id: string, label: string): Question =>
  settled(`the option ${id}`, id, 'remote', [{ id, label, style: 'secondary' }]);

/** Every option a device or an agent is known to offer, the ones of a plan aside, and three nobody knows. */
const options = [
  taken('allow_once', 'Allow once'),
  taken('allow-once', 'Yes'),
  taken('accept', 'Approve'),
  taken('allow_session', 'Allow for this session'),
  taken('acceptForSession', 'Approve for this session'),
  taken('allow-always', 'Allow always'),
  taken('always_allow', 'Always allow'),
  taken('always-allow', 'Always allow'),
  taken('decline', 'Decline'),
  taken('reject', 'Reject'),
  taken('reject_once', 'Reject once'),
  taken('reject-once', 'No'),
  taken('cancel', 'Stop the turn'),
  taken('reject_always', 'Reject always'),
  taken('reject-always', 'Reject always'),
  taken('always_reject', 'Always reject'),
  taken('always-reject', 'Always reject'),
  taken('proceed', 'Proceed'),
  taken('dont_allow', 'Do not allow'),
  taken('allow_unless_asked', 'Allow unless asked'),
];

const over = (name: string, fields: Fields): Question => asks(`no longer needed: ${name}`, { status: 'expired', ...fields });

const PAGE = 'https://docs.example.com/a';

/** A line for each kind of request there is. */
const kinds = [
  over('to run a command, which goes without the folder it begins with', {
    title: 'cd web && npm ci',
    input: { command: 'cd web && npm ci\nnpm test' },
  }),
  over('to read a file', { tool: 'Read', tool_kind: 'read', title: '/etc/hosts' }),
  over('to change a file', { tool: 'Edit', tool_kind: 'edit', title: 'src/a.py' }),
  over('to change three files', { tool: 'apply_patch', tool_kind: 'edit', title: 'src/a.py +2 more' }),
  over('to make a file', { tool: 'Write', tool_kind: 'write', title: 'docs/new.md' }),
  over('to look for something', { tool: 'Grep', tool_kind: 'search', title: 'clock in tests' }),
  over('to open a page', { tool: 'WebFetch', tool_kind: 'web', title: PAGE, input: { url: PAGE } }),
  over('to use a tool', { tool: 'mcp__tracker__search', tool_kind: 'mcp', title: 'search' }),
  over('to start a sub-agent', { tool: 'Task', tool_kind: 'subagent', title: 'Audit clocks' }),
  over('to change the to-dos', { tool: 'TodoWrite', tool_kind: 'todo', title: '3 items' }),
  over('for access', {
    tool: 'Permissions',
    tool_kind: 'other',
    title: 'x',
    input: { permissions: { fileSystem: { read: null, write: ['/Users/me/Library/Caches'] }, network: { enabled: true } } },
  }),
  over('for access there are no words for', {
    tool: 'Permissions',
    tool_kind: 'other',
    title: 'x',
    input: { permissions: { macos: { automation: true } } },
  }),
];

export const ofEndings: readonly Question[] = [...offered, ...answered, ...options, ...kinds];
