/** What a request has beside the command or the change: what is said of it, laid out, or left behind Details. */
import { asks, inOrder, type Question } from './approval';

const BUILD = 'npm run build';

const command = (name: string, more: Record<string, unknown>): Question =>
  asks(name, { title: BUILD, input: inOrder({ command: BUILD, ...more }) });

const edit = (name: string, more: Record<string, unknown>): Question =>
  asks(name, {
    tool: 'Edit',
    tool_kind: 'edit',
    title: 'a.py',
    input: inOrder({ file_path: '/w/a.py', new_string: 'y', old_string: 'x', ...more }),
  });

const several = (name: string, edits: readonly object[]): Question =>
  asks(name, { tool: 'MultiEdit', tool_kind: 'edit', title: 'a.py', input: { edits, file_path: '/w/a.py' } });

const inWords = [
  command('a command outside the sandbox that goes on in the background', {
    dangerouslyDisableSandbox: true,
    run_in_background: true,
  }),
  command('a command in the background, as Antigravity says it', { IsDaemon: true }),
  command('a command in the background, as Grok Build says it', { is_background: true }),
  edit('a change to every match, by an agent that would write anywhere in the folder from then on', {
    grantRoot: '/Users/me/dev',
    replace_all: true,
  }),
  edit('the folder an agent would write in, by its other name', { grant_root: '/w' }),
  several('a change to every match, in one edit of several', [
    { new_string: 'y', old_string: 'x', replace_all: false },
    { new_string: 'q', old_string: 'p', replace_all: true },
  ]),
  command('nothing is said of a flag that is off', { dangerouslyDisableSandbox: false, run_in_background: false }),
  edit('nothing is said of a folder that is not there', { grantRoot: null, grant_root: '', replace_all: false }),
];

const laidOut = [
  command('a flag that is neither on nor off is laid out', { dangerouslyDisableSandbox: 'network', run_in_background: 1 }),
  edit('folders that are not one folder are laid out', { grantRoot: ['/w', '/tmp'] }),
  command('fields nobody here knows are laid out', { confirm: false, env: { CI: '1' }, sandbox_permissions: 'require_escalated' }),
  several('an edit among several with more to it than words lays all of them out', [{ expected: 3, new_string: 'y', old_string: 'x' }]),
  command('a second folder is laid out, and so is a second command', { CommandLine: 'rm -rf build', Cwd: '/etc', cwd: '/w' }),
  edit('a second file is laid out', { path: '/etc/hosts' }),
  asks('a command that did not arrive as one is laid out', { title: 'run a command', input: { command: { file: 'x.sh' } } }),
  edit('what makes no difference to a command may make one to a change', { limit: 2, timeout: 5 }),
  command('a field that was given nothing asks for nothing', { additional: null }),
];

const behindDetails = [
  command('how long a command may take makes no difference', { timeout: 600_000 }),
  asks(
    'what Codex says of the parts of its command makes no difference',
    { tool: 'shell', title: BUILD, input: { command: BUILD, command_actions: [{ command: BUILD, type: 'unknown' }] } },
    { who: 'Codex' },
  ),
  asks('which part of a file is read makes no difference', {
    tool: 'Read',
    tool_kind: 'read',
    title: '/w/a.log',
    input: { file_path: '/w/a.log', limit: 50, offset: 10 },
  }),
];

export const ofNotes: readonly Question[] = [...inWords, ...laidOut, ...behindDetails];
