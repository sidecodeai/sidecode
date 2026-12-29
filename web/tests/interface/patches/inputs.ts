/** What the details of a step show of what its tool was given. */
import { stepInput } from '../../../src/features/chat/blocks/stepInput';
import { toolKindOf } from '../../../src/features/chat/stepWords';
import type { ToolCallEvent } from '../../../src/protocol/types';
import { numbered, tool, type Event } from '../events';

interface Question {
  readonly name: string;
  readonly event: ToolCallEvent;
}

const given = (name: string, kind: string, title: string, input: Event, more: Event = {}): Question => ({
  name,
  event: numbered({ ...tool('t', kind, title), input, ...more })[0] as ToolCallEvent,
});

const commands = [
  given('a command, what it is for, where it ran, and the rest', 'shell', 'cd web && npm test', {
    command: 'cd web && npm test\n  --run',
    cwd: '/dev/web',
    description: 'Run the tests',
    timeout: 5000,
  }),
  given('the title is the command where the input has none', 'shell', 'git status', {}),
  given("a title that is the tool's own name is no command", 'shell', 'KillShell', { shell_id: 'b1' }, { tool: 'KillShell' }),
  given('a command under another name', 'shell', 'npm', { CommandLine: 'npm test', Cwd: '/dev/web' }),
  given('a command in the call of a shell', 'shell', 'npm test', { command: "/bin/zsh -lc 'npm test'" }),
  given('a command in the call of a shell that has lost its quotes', 'shell', 'npm', { command: '/bin/zsh -lc npm run typecheck' }),
  given('a command that came as its words', 'shell', 'git commit', { command: ['git', 'commit', '-m', 'Fix it'] }),
  given('what is blank or nothing is no note', 'shell', 'ls', { command: 'ls', cwd: null, description: ' ' }),
];

const readings = [
  given('a reading that was a command, beside the file its title names', 'read', 'a.py +1 more', {
    command: "/bin/zsh -lc 'sed -n 1,80p a.py && cat b.py'",
    cwd: '/dev/web',
  }),
  given('a path whose end is the title is not said again', 'read', 'auth/session.py', {
    file_path: '/dev/gateway/auth/session.py',
    offset: 40,
  }),
  given('nothing is left to say of a file that was read', 'read', 'a.py', { file_path: '/dev/web/a.py' }),
  given('what was looked for is in the title, and where is not', 'search', 'clock in tests', { path: 'tests', pattern: 'clock' }),
];

const PATCH = { path: 'a.py', additions: 1, deletions: 1, patch: '@@ -1 +1 @@\n-a\n+b' };
const EDIT = { file_path: '/dev/a.py', new_string: 'b', old_string: 'a', replace_all: true };

const changes = [
  given('what the patch says is not said again', 'edit', 'a.py', EDIT, { diff: PATCH }),
  given('without a patch, which a brief page leaves out, it is', 'edit', 'a.py', EDIT, {
    diff: { path: 'a.py', additions: 1, deletions: 1, patch_truncated: true },
  }),
];

const lists = [
  given('a to-do list', 'todo', '2 items', {
    todos: [
      { activeForm: 'Finding it', content: 'Find it', status: 'completed' },
      { activeForm: 'Fixing it', content: 'Fix it', status: 'in_progress' },
    ],
  }),
  given('a plan, whose parts have other names', 'todo', '2 items', {
    explanation: 'The clocks come first',
    plan: [
      { status: 'completed', step: 'Find it' },
      { status: 'pending', step: 'Fix it' },
    ],
  }),
  given('a list of one thing, whose parts have other names again', 'todo', '1 item', { items: [{ text: 'Find it' }] }),
  given('a list with a part nobody can read stays as it was sent', 'todo', '2 items', {
    todos: [{ content: 'Find it', status: 'completed' }, 'just words'],
  }),
];

const others = [
  given("a sub-agent's brief, and what kind of agent it is", 'subagent', 'Audit clocks', {
    description: 'Audit clocks',
    prompt: 'Look at every clock.',
    subagent_type: 'Explore',
  }),
  given('a question to a page is no brief', 'web', 'https://a.dev/clocks', { prompt: 'What is it?', url: 'https://a.dev/clocks' }),
  given('everything a tool nobody here knows was given', 'mcp', 'issue 12', { labels: ['bug'], number: 12, owner: { login: 'octo', type: null } }, {
    tool: 'mcp__github__get_issue',
  }),
  { name: 'a tool that was given nothing', event: numbered(tool('t', 'web', 'https://a.dev/clocks'))[0] as ToolCallEvent },
];

export const inputs: readonly Question[] = [...commands, ...readings, ...changes, ...lists, ...others];

export function inputOf({ event }: Question): object {
  const { notes, command, prompt, todos, rest } = stepInput(event, toolKindOf(event));
  return { notes: notes.length === 0 ? undefined : notes, command, prompt, todos, rest };
}
