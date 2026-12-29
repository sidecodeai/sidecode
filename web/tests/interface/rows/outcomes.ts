/** What a row of steps says behind its sentence: how it went. */
import { tool, type Event } from '../events';
import { conversation } from './conversation';

const failed = (id: string, more: Event = {}): Event => tool(id, 'shell', 'pytest -k refresh', { status: 'failed', ...more });
const cancelled = tool('s2', 'shell', 'sleep 99', { status: 'cancelled' });
const ls = tool('s1', 'shell', 'ls');

export const outcomes = [
  conversation('a failure in the words of the device', [failed('s1', { summary: '2 failed' })]),
  conversation('a failure nobody has words for', [failed('s1')]),
  conversation('a failure in more words than the end of a line can hold', [
    failed('s1', { summary: `${'a long story '.repeat(12)}\nand more` }),
  ]),
  conversation('two failures among three, not the last of them', [failed('s1'), failed('s2'), tool('s3', 'shell', 'ls')]),
  conversation('a step that was cancelled', [cancelled]),
  conversation('the last of two was cancelled', [ls, cancelled]),
  conversation('the first of two was cancelled, which says nothing of the row', [cancelled, ls]),
  conversation('a failure and then a step that was cancelled', [failed('s1'), cancelled]),
  conversation('a success with a summary', [tool('s1', 'shell', 'pytest --count 100', { summary: '100 passed' })]),
  conversation('a success whose summary says nothing', [tool('s1', 'shell', 'ls', { summary: 'exit 0' })]),
  conversation('two successes with summaries, which are not said', [
    tool('s1', 'shell', 'pytest --count 100', { summary: '100 passed' }),
    tool('s2', 'shell', 'pytest --count 10', { summary: '10 passed' }),
  ]),
  conversation('a change, whose summary only counts its files', [
    tool('e1', 'edit', 'a.py', { summary: '1 file', diff: { path: 'a.py', additions: 1, deletions: 0 } }),
  ]),
  conversation('a change that failed', [
    tool('e1', 'edit', 'a.py', { status: 'failed', summary: 'no match', diff: { path: 'a.py', additions: 1, deletions: 0 } }),
  ]),
  conversation('a file that could not be read', [tool('r1', 'read', 'a.py', { status: 'failed', summary: 'no such file' })]),
];
