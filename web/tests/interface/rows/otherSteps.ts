/** Rows about pages, tools and sub-agents, and about thinking. */
import { said, thought, tool, under, type Event } from '../events';
import { conversation } from './conversation';

/** A tool of an MCP server, which carries the server's name. */
const issue = (id: string, title: string, more: Event = {}): Event => ({ ...tool(id, 'mcp', title, more), tool: 'mcp__github__get_issue' });

const tools = [
  conversation('two pages of one site, which was looked up twice', [
    tool('w1', 'web', 'https://a.dev/x'),
    tool('w2', 'web', 'https://a.dev/y'),
  ]),
  conversation('one search that was made twice', [tool('q1', 'search', 'utcnow'), tool('q2', 'search', 'utcnow')]),
  conversation('a tool, by what it was used on', [issue('m1', 'issue 12')]),
  conversation('a tool that was used on three things, by its own name', [
    issue('m1', 'issue 12'),
    issue('m2', 'issue 13'),
    issue('m3', 'issue 14'),
  ]),
  conversation('two tools, one of which was used twice', [
    issue('m1', 'issue 12'),
    issue('m2', 'issue 13'),
    { ...tool('m4', 'mcp', ''), tool: 'playwright.browser_click' },
  ]),
  conversation('what a tool was given may be called a description, and is none', [
    issue('m1', 'create_issue', { input: { description: 'The login fails' } }),
  ]),
  conversation('a sub-agent that took one step', [
    tool('task', 'subagent', 'Audit clocks'),
    under('task', tool('in1', 'read', 'clock.py')),
  ]),
  conversation('the steps of a sub-agent and of its own sub-agent, and not what was asked twice', [
    tool('task', 'subagent', 'Audit clocks', { summary: 'Audit clocks' }),
    under('task', tool('in1', 'read', 'clock.py')),
    under('task', tool('in2', 'subagent', 'Look closer')),
    under('in2', thought('in3')),
    under('task', said('in4', 'All good')),
  ]),
  conversation('two sub-agents, with the steps of both', [
    tool('t1', 'subagent', 'Audit clocks'),
    under('t1', tool('in1', 'read', 'clock.py')),
    tool('t2', 'subagent', 'Fix them'),
    under('t2', tool('in2', 'edit', 'clock.py')),
    under('t2', tool('in3', 'shell', 'pytest')),
  ]),
];

/** One thought this app watched, or read from history, where only its end is known. */
const watched = (seq: number, done: boolean): Event => ({
  seq,
  first_seq: 5,
  ts: seq * 1000,
  kind: 'thinking',
  block_id: 'th',
  delta: 'x',
  done,
});
const read: Event = { seq: 14, first_seq: 5, ts: 14_000, kind: 'thinking', block_id: 'th', text: 'xxx', done: true };

const thinking = [
  conversation('a thought and how long it took', [thought('th1', { duration_ms: 12_400 })]),
  conversation('a thought of more than a minute', [thought('th1', { duration_ms: 72_000 })]),
  conversation('a thought in two parts', [thought('th1', { duration_ms: 4000 }), thought('th2', { duration_ms: 8000 })]),
  conversation('one part without a time leaves all of it unsaid', [thought('th1', { duration_ms: 4000 }), thought('th2')]),
  conversation('a thought of less than a second', [thought('th1', { duration_ms: 300 })]),
  conversation('a thought in twelve parts', Array.from({ length: 12 }, (_, i) => thought(`th${i + 1}`))),
  conversation('a thought this app watched from its beginning', [watched(5, false), watched(6, false), watched(14, true)]),
  conversation('the same read from history, which says when it ended and no more', [read]),
];

export const otherSteps = [...tools, ...thinking];
