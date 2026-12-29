/** One, two and many steps of each kind, and one that failed among several. */
import { tool, type Event } from '../events';
import { conversation } from './conversation';

/** What four steps of a kind were done to. */
const TITLES: Readonly<Record<string, readonly string[]>> = {
  shell: ['ls', 'git status', 'npm ci', 'pytest -k refresh'],
  read: ['auth/session.py', 'conftest.py', 'clock.py', 'tokens.py'],
  edit: ['auth/session.py', 'conftest.py', 'clock.py', 'tokens.py'],
  write: ['docs/clock.md', 'docs/tokens.md', 'CHANGELOG.md', 'README.md'],
  search: ['refresh_token', 'FrozenClock', 'monotonic', 'utcnow'],
  web: ['https://docs.pytest.org/en/stable/', 'https://peps.python.org/pep-0418/', 'https://example.com/a', 'vite 6 changes'],
  subagent: ['Audit clocks', 'Fix them', 'Test them', 'Write it down'],
  todo: ['3 items', '4 items', '4 items done', '5 items'],
};

const AMOUNTS: [words: string, count: number][] = [
  ['one', 1],
  ['two', 2],
  ['four', 4],
];

const stepsOf = (kind: string, count: number, last: Event = {}): Event[] =>
  (TITLES[kind] ?? []).slice(0, count).map((title, index, all) =>
    tool(`t${index + 1}`, kind, title, index === all.length - 1 ? last : {}),
  );

const TOOLS = ['mcp__github__get_issue', 'mcp__github__list_issues', 'playwright.browser_click', 'ask_ada'];
const toolsOf = (count: number): Event[] =>
  TOOLS.slice(0, count).map((name, index) => ({ ...tool(`t${index + 1}`, 'mcp', ''), tool: name }));

export const counts = [
  ...Object.keys(TITLES).flatMap((kind) =>
    AMOUNTS.map(([words, count]) => conversation(`${kind}: ${words}`, stepsOf(kind, count))),
  ),
  ...AMOUNTS.map(([words, count]) => conversation(`tool: ${words}`, toolsOf(count))),
  ...Object.keys(TITLES).map((kind) =>
    conversation(`${kind}: one of four failed`, stepsOf(kind, 4, { status: 'failed', summary: 'what went wrong' })),
  ),
];
