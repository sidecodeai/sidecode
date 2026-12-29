/** Pages, searches and tools an agent asks for, and what it gives them. */
import { asks, type Question } from './approval';

const PAGE = 'https://docs.example.com/a?b=1';

const pagesAndSearches = [
  asks('a page goes by its host, with the whole address under it', {
    tool: 'WebFetch',
    tool_kind: 'web',
    title: PAGE,
    input: { url: PAGE },
  }),
  asks('a page stays in sight where the reason is the title', {
    tool: 'WebFetch',
    tool_kind: 'web',
    title: PAGE,
    reason: 'Check how often to ping',
    input: { prompt: 'How often?', url: PAGE },
  }),
  asks('a page whose address is in the title alone', { tool: 'browse', tool_kind: 'web', title: PAGE }),
  asks(
    'a page, as Antigravity names its address',
    { tool: 'read_url_content', tool_kind: 'web', title: 'the docs', input: { Url: PAGE } },
    { who: 'Antigravity' },
  ),
  asks('without an address the web is asked a question', {
    tool: 'WebSearch',
    tool_kind: 'web',
    title: 'websocket ping',
    input: { query: 'websocket ping' },
  }),
  asks('what is looked for in files, and apart from it where', {
    tool: 'Grep',
    tool_kind: 'search',
    title: 'refresh_window in /Users/me/dev/gateway',
    input: { path: '/Users/me/dev/gateway', pattern: 'refresh_window' },
  }),
];

const ofAnAgent = [
  asks('a job for a sub-agent goes by its description', {
    tool: 'Task',
    tool_kind: 'subagent',
    title: 'Audit clocks',
    input: { description: 'Audit clocks', prompt: 'Look at every clock.', subagent_type: 'Explore' },
  }),
  asks('a list of to-dos has no name', {
    tool: 'TodoWrite',
    tool_kind: 'todo',
    title: '1 item',
    input: { todos: [{ content: 'Find it', status: 'pending' }] },
  }),
  asks('a tool nobody here knows, and under it what it is called with where none of its arguments says that', {
    tool: 'NewThing',
    tool_kind: 'other',
    title: 'the nightly build',
    input: { force: true },
  }),
  asks('a tool nobody here knows, one of whose arguments says what it is called with', {
    tool: 'NewThing',
    tool_kind: 'other',
    title: 'the nightly build',
    input: { job: 'the nightly build\nall of it' },
  }),
  asks('a tool nobody here knows, whose title is the reason', {
    tool: 'NewThing',
    tool_kind: 'other',
    title: 'Start the nightly build',
    reason: 'Start the nightly build',
    input: { force: true },
  }),
  asks('a tool that is its own title', { tool: 'KillShell', tool_kind: 'other', title: 'KillShell', input: { shell_id: 'b1' } }),
];

const SEARCH = { tool: 'mcp__tracker__search', tool_kind: 'mcp', title: 'search' } as const;

const ofAServer = [
  asks("a server's tool goes by the end of its name, and all it is given is laid out", {
    ...SEARCH,
    input: {
      after: null,
      all: false,
      deep: { a: [1, { b: 'c\nd' }], e: {} },
      limit: 50,
      note: '',
      query: 'order by\n  created',
    },
  }),
  asks("a server's tool stays in sight where the reason is the title", {
    ...SEARCH,
    reason: 'See whether somebody met this before',
    input: { query: 'clock' },
  }),
  asks("what a server's tool is given means nothing here, whatever it is called", {
    ...SEARCH,
    input: {
      cwd: '/tmp',
      dangerouslyDisableSandbox: true,
      description: 'Seen twice',
      grantRoot: '/',
      reason: 'None',
      timeout: 5,
    },
  }),
  asks("a server's tool from a terminal, with its arguments in the preview", {
    ...SEARCH,
    input: {
      description: 'Searches the tracker.',
      input_preview: '{"description":"Flaky login","tool_name":"x"}',
      tool_name: SEARCH.tool,
    },
  }),
  asks('a preview of arguments that was cut is one argument', {
    ...SEARCH,
    input: {
      description: 'Searches the tracker.',
      input_preview: '{"query":"order by created, then by the n…',
      tool_name: SEARCH.tool,
    },
  }),
  asks('an argument that is called a preview itself', { ...SEARCH, input: { input_preview: '{"a":1}', to: 'all' } }),
];

export const ofTools: readonly Question[] = [...pagesAndSearches, ...ofAnAgent, ...ofAServer];
