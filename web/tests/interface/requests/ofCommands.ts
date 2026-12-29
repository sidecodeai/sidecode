/** Commands an agent asks to run: what of the request is the command, and what is the reason. */
import { asks, type Fields, type Question } from './approval';

const WEB = '/Users/me/dev/web';

const plain = [
  asks(
    'the whole command, of which the title is one line',
    { title: 'cd web && npm ci \\', input: { command: 'cd web && npm ci \\\n  && npm test' } },
    { cwd: WEB },
  ),
  asks('the title, where the device sent no more than that', { title: 'ls' }, { cwd: '/home/me/dev/web' }),
  asks('what nobody would see in a command is in it as it came', {
    title: 'echo safe',
    input: { command: 'echo safe\u202e # \rrm -rf ~' },
  }),
];

/** A command as Codex asks for it: the call of a shell, whose first line is the title as well. */
const ofCodex = (name: string, call: string, more: Fields = {}): Question =>
  asks(
    name,
    { tool: 'shell', title: call.split('\n')[0], input: { command: call, cwd: WEB }, ...more },
    { who: 'Codex', cwd: '/Users/me/dev' },
  );

const calls = [
  ofCodex('Codex hands its commands to a shell: the call waits behind Details', "/bin/zsh -lc 'npm run typecheck'"),
  ofCodex('a call the device cut has lost the quote it ends in', "/bin/zsh -lc 'npm ci\nnpm run typecheck\n…[truncated]", {
    input_truncated: true,
  }),
  ofCodex('the title, where all of the input was cut away', "/bin/zsh -lc 'npm ci", { input: {}, input_truncated: true }),
  ofCodex('a call without quotes stays as it came, for a shell would run its first word alone', '/bin/zsh -lc npm run typecheck'),
  ofCodex('a call that ends in no quote stays as it came where nobody says that it was cut', "/bin/zsh -lc 'npm run typecheck"),
];

const byOtherNames = [
  asks(
    'Grok Build files a command under no kind',
    { tool: 'execute', tool_kind: 'other', title: 'Run', input: { command: 'ls -la' } },
    { who: 'Grok Build' },
  ),
  asks(
    'Antigravity has its own names for the fields',
    { tool: 'run_command', title: 'ls', input: { CommandLine: 'ls -la', Cwd: WEB } },
    { who: 'Antigravity', cwd: '/Users/me/dev' },
  ),
  asks('a command that came as its words', { title: 'ls', input: { command: ['bash', '-lc', 'ls -la'] } }),
  asks('a tool nobody here knows that runs a command is named under it', {
    tool: 'on_host',
    tool_kind: 'other',
    title: 'uptime',
    input: { command: 'uptime', host: 'db-1' },
  }),
  asks("a server's tool runs no command, whatever its argument is called", {
    tool: 'mcp__box__run',
    tool_kind: 'mcp',
    title: 'run',
    input: { command: 'ls' },
  }),
];

/** A command that waits in a terminal: a relay sends the whole input as one text. */
const fromATerminal = [
  asks('a command from a terminal, which its relay previews as it is', {
    title: 'pytest -k pairing',
    input: { description: 'Run the pairing tests', input_preview: 'pytest -k pairing -q', tool_name: 'Bash' },
  }),
  asks('a command from a terminal, which its relay previews as JSON', {
    title: 'pytest',
    input: { description: 'Run the pairing tests', input_preview: '{"command":"pytest -q"}', tool_name: 'Bash' },
  }),
  asks('a preview the relay cut is shown as far as it came', {
    title: 'python - <<EOF',
    input: { input_preview: '{"command":"python - <<EOF\\nprint(1)', tool_name: 'Bash' },
  }),
];

const TESTS = 'uv run pytest -k pairing';

const because = (name: string, said: Record<string, string>, more: Fields = {}): Question =>
  asks(name, { title: TESTS, input: { command: TESTS, ...said }, ...more });

const reasons = [
  because(
    "the agent's reason is the title, and what else it says waits behind Details",
    { description: 'Look at the pairing tests once more' },
    { reason: 'Run the pairing tests' },
  ),
  because('a device that does not say the reason has it in the input', { description: 'Run the\n  pairing tests' }),
  because('a reason ends at 200 characters, and not in a blank', { description: `Now ${'tick '.repeat(45)}` }),
  because('what Claude Code writes where it has no words is no reason', { description: 'Run shell command' }),
  because('the command once more is no reason', { description: TESTS }),
  because('blanks are no reason', { description: ' ', reason: '' }),
  asks("what a server's tool is given is never the reason", {
    tool: 'mcp__tracker__open',
    tool_kind: 'mcp',
    title: 'open',
    input: { description: 'Seen twice today', reason: 'Because' },
  }),
];

export const ofCommands: readonly Question[] = [...plain, ...calls, ...byOtherNames, ...fromATerminal, ...reasons];
