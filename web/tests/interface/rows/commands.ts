/** Rows about commands: what one is called, and which of several. */
import { tool, type Event } from '../events';
import { conversation } from './conversation';

/** A command that has run. A device calls it by its first line. */
const ran = (id: string, command: string, more: Event = {}): Event =>
  tool(id, 'shell', command.split('\n')[0] ?? '', { input: { command }, ...more });

/** One the agent said a word on. */
const said = (id: string, command: string, description: string, more: Event = {}): Event =>
  ran(id, command, { input: { command, description }, ...more });

const TWO_LINES = 'cd web && \\\n  npm test';
const FAILED = { status: 'failed', summary: '2 failed' };
const LOGS = 'Show the failed build logs';

const show = said('s1', 'gh run view 4121 --log-failed', 'Show the failed builds');
const test = said('s2', 'cd web && npm test', 'Run the tests\nand say what failed', FAILED);
const logs = ['4121', '4118', '4102'].map((id) => said(`l${id}`, `gh run view ${id}`, LOGS));

const named = [
  conversation('a command after a change of folder', [tool('s1', 'shell', 'cd web && npm test')]),
  conversation('the last of two is named, without the folder it went into', [
    tool('s1', 'shell', 'ls'),
    tool('s2', 'shell', 'cd "my app" && npm test'),
  ]),
  conversation('a command of several lines, by the first with anything on it', [
    tool('s1', 'shell', '\npython - <<EOF\nprint(1)\nEOF'),
  ]),
  conversation('a line that goes on, without its backslash', [tool('s1', 'shell', 'pytest \\\n  -k refresh')]),
  conversation('a command whose first line only changes the folder', [ran('s1', TWO_LINES)]),
  conversation('two commands whose first lines are the same', [ran('s1', TWO_LINES), ran('s2', 'cd web && \\\n  npm run build')]),
  conversation('the shell Codex calls for each of them', [ran('s1', "/bin/zsh -lc 'cd web && npm test'")]),
  conversation('the same, cut off by the device', [ran('s1', "/bin/zsh -lc 'python3 - <<EOF\nprint(1)\n…[truncated]")]),
  conversation('the same in a title that ends before its quotes do', [tool('s1', 'shell', '/bin/bash -lc "git log --oneline')]),
  conversation('the same with the quotes gone', [ran('s1', '/bin/zsh -lc cd web && npm test')]),
];

const inWords = [
  conversation('a command in the words of the agent, with no second verb before them', [test]),
  conversation('two of them', [show, test]),
  conversation('three of them, one of which failed', [test, show, said('s3', 'make', 'Build it')]),
  conversation('Chinese words for the last of two', [show, said('s3', 'make', '构建一遍')]),
  conversation('the last one came without a word on it', [said('s1', 'git log', 'Show the history'), tool('s2', 'shell', 'npm test')]),
  conversation('words with nothing in them', [said('s1', 'npm test', ' ')]),
  conversation('one command in two descriptions', [
    said('s1', 'pytest', 'Run the tests'),
    said('s2', 'pytest', 'Run them again'),
  ]),
  conversation('three commands in the same words', logs),
  conversation('the same, and one that failed', [...logs, said('l4099', 'gh run view 4099', LOGS, FAILED)]),
  conversation('the same, and one in other words before them', [said('s1', 'gh run list', 'List the builds'), ...logs]),
  conversation('one without words before one with them', [ran('s1', 'gh auth status'), ...logs.slice(0, 1)]),
  conversation('two commands in the same Chinese words', [
    said('s1', 'gh run view 1', '查看失败的构建日志'),
    said('s2', 'gh run view 2', '查看失败的构建日志'),
  ]),
];

export const commands = [
  ...named,
  ...inWords,
  conversation('one command that ran three times', ['s1', 's2', 's3'].map((id) => tool(id, 'shell', 'pytest'))),
];
