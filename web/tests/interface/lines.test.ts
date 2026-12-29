import { ask, casesFile } from './cases';
import { activityLine } from '../../src/features/sessions/activityLine';
import type { Session, SessionActivity, SessionState } from '../../src/protocol/types';
import { words } from './bothLanguages';
import { activity, sessionWith } from './protocol';

const NOW = Date.UTC(2026, 11, 23, 14, 0);
const MINUTE = 60_000;
/** 15:50 on the same day. */
const LATER = NOW + 110 * MINUTE;
const NEXT_DAY = Date.UTC(2026, 11, 24, 1, 5);

const session = (fields: Partial<Session>): Session => sessionWith({ cwd: '/Users/me/dev/orbit/gateway', ...fields });

const step = (toolKind: string, text?: string, more: Partial<SessionActivity> = {}): SessionActivity =>
  activity('step', { tool_kind: toolKind, text, ...more });
const described = (text: string): SessionActivity => step('shell', text, { described: true });
const running = (ago: number, more: Partial<Session> = {}): Session =>
  session({ state: 'running', turn: { turn_id: 't', started_at: NOW - ago }, ...more });
const resume = (at: number, estimated = false): Session['resume'] => ({ at, estimated, attempts: 0 });
const atWork = (working: number): Session['subagents'] => ({ working, items: [] });
const inTerminal = { state: 'readonly', control: 'terminal' } as const;

const WAITING: [string, Session][] = [
  [
    'an approval that waits, and what for',
    session({ state: 'needs_approval', activity: activity('ask', { tool_kind: 'shell', text: 'reinstall the dependencies' }) }),
  ],
  [
    'an approval for several files',
    session({ state: 'needs_approval', activity: activity('ask', { tool_kind: 'edit', text: 'a.py +2 more' }) }),
  ],
  ['an approval nobody said anything about', session({ state: 'needs_approval' })],
  [
    'an approval, and the reply before it, which is not what it waits for',
    session({ state: 'needs_approval', activity: activity('reply', { text: 'All the types check.' }) }),
  ],
  [
    'a question that waits',
    session({ state: 'needs_input', activity: activity('ask', { text: 'Which port should it listen on?' }) }),
  ],
];

const FAILED: [string, Session][] = [
  ['an error, and why', session({ state: 'error', activity: activity('failed', { text: 'the build broke' }) })],
  [
    'at rest after a turn that failed',
    session({ state: 'idle', activity: activity('failed', { text: 'the build broke' }) }),
  ],
  [
    'in its terminal after a turn that failed',
    session({ ...inTerminal, activity: activity('failed', { text: 'the build broke' }) }),
  ],
  ['an error only the device has words for', session({ state: 'error', state_detail: 'exit code 1' })],
  ['an error nobody has words for', session({ state: 'error' })],
  ['an error at the usage limit', session({ state: 'error', activity: activity('limit') })],
];

const RUNNING: [string, Session][] = [
  ['a command', session({ state: 'running', activity: step('shell', 'pytest') })],
  ['a file that is read', session({ state: 'running', activity: step('read', 'session.py') })],
  ['two files that are read', session({ state: 'running', activity: step('read', 'a.py +1 more') })],
  ['three files that are read', session({ state: 'running', activity: step('read', 'a.py +2 more') })],
  ['many files that are changed', session({ state: 'running', activity: step('edit', 'a.py +12 more') })],
  ['a file whose name has a count in it', session({ state: 'running', activity: step('read', 'notes +2 more.md') })],
  ['a search for what looks like a count', session({ state: 'running', activity: step('search', 'a +2 more') })],
  ['a tool of an MCP server', session({ state: 'running', activity: step('mcp', 'get_issue') })],
  ['a kind of tool nobody here has heard of', session({ state: 'running', activity: step('telepathy', 'ask_ada') })],
  ['a to-do list', session({ state: 'running', activity: step('todo') })],
  ['a command in the words of the agent', session({ state: 'running', activity: described('Run the auth tests') })],
  ['a command in Chinese words', session({ state: 'running', activity: described('跑完整的认证测试') })],
  ['Chinese words that say it goes on', session({ state: 'running', activity: described('在后台启动服务') })],
  ['Chinese words that say so with two characters', session({ state: 'running', activity: described('正在重建索引') })],
  ['an agent that thinks', session({ state: 'running', activity: activity('think') })],
  ['an agent that writes its reply', session({ state: 'running', activity: activity('write') })],
  ['a turn nobody describes, after four minutes', running(4 * MINUTE)],
  ['a turn nobody describes, after more than two hours', running(135 * MINUTE)],
  ['a turn nobody describes, in its first minute', running(20_000)],
  ["a turn that began later than now, by a device's clock that runs ahead", running(-MINUTE)],
  ['a turn nobody dated', session({ state: 'running' })],
  ['a step nobody named', running(4 * MINUTE, { activity: step('read') })],
  ['an activity nobody here has heard of', running(4 * MINUTE, { activity: activity('dream' as SessionActivity['kind']) })],
  ['a turn that has only the reply of the last one', running(20_000, { activity: activity('reply', { text: 'Done.' }) })],
  ['a session that is starting', session({ state: 'starting' })],
];

const WITH_SUBAGENTS: [string, Session][] = [
  ['a command, with two sub-agents at work', session({ state: 'running', activity: step('shell', 'pytest'), subagents: atWork(2) })],
  ['an agent that thinks, with one', session({ state: 'running', activity: activity('think'), subagents: atWork(1) })],
  ['an agent that handed the work over', running(4 * MINUTE, { subagents: atWork(3) })],
  ['the same with one, and its last words', running(20_000, { activity: activity('reply', { text: 'Done.' }), subagents: atWork(1) })],
  ['sub-agents that are all over', session({ state: 'running', activity: step('shell', 'pytest'), subagents: atWork(0) })],
  ['an approval, with sub-agents at work', session({ state: 'needs_approval', activity: activity('ask', { text: 'x' }), subagents: atWork(2) })],
];

const LIMITED: [string, Session][] = [
  [
    'a resume that is set, before everything else',
    session({ state: 'idle', resume: resume(LATER), activity: activity('limit') }),
  ],
  ['a resume on another day', session({ state: 'idle', resume: resume(NEXT_DAY) })],
  ['a resume at a time the device worked out', session({ state: 'idle', resume: resume(LATER, true) })],
  ['a resume that is set while an approval waits', session({ state: 'needs_approval', resume: resume(LATER) })],
  [
    'out of quota until a time the vendor named',
    session({ state: 'idle', activity: activity('limit', { resets_at: LATER }) }),
  ],
  [
    'out of quota, and the vendor named no time',
    session({ state: 'idle', activity: activity('limit', { resets_at: null }) }),
  ],
];

const AT_REST: [string, Session][] = [
  ['the last thing it said', session({ state: 'idle', activity: activity('reply', { text: 'All the types check.' }) })],
  [
    'the last thing it said, in its terminal',
    session({ ...inTerminal, activity: activity('reply', { text: 'All the types check.' }) }),
  ],
  [
    'the last thing it said before it was closed',
    session({ state: 'stopped', activity: activity('reply', { text: 'All the types check.' }) }),
  ],
  ['a session in its terminal that said nothing', session(inTerminal)],
  ['a session that said nothing', session({ state: 'idle' })],
  ['a session that was closed and said nothing', session({ state: 'stopped' })],
  ['a reply without words', session({ state: 'idle', activity: activity('reply') })],
  ['a folder outside every home', session({ state: 'idle', cwd: '/srv/orbit' })],
  [
    'a state nobody here has heard of',
    session({ state: 'hibernating' as SessionState, activity: activity('reply', { text: 'Done.' }) }),
  ],
];

const OFFLINE: [string, Session][] = [
  ['offline, last heard of at a step', session({ state: 'running', activity: step('shell', 'pytest') })],
  ['offline, last heard of with sub-agents at work', session({ state: 'running', subagents: atWork(2) })],
  ['offline, last heard of waiting', session({ state: 'needs_approval', activity: activity('ask', { text: 'x' }) })],
  ['offline after a turn that failed', session({ state: 'idle', activity: activity('failed', { text: 'x' }) })],
  ['offline with a resume that is set', session({ state: 'idle', resume: resume(LATER) })],
  ['offline, and the last thing it said', session({ state: 'idle', activity: activity('reply', { text: 'Done.' }) })],
];

const asked = (online: boolean) => ([name, of]: [string, Session]) => ({ name, session: of, online, now: NOW });

casesFile('lines', 'The second line of a session in the list: what it is doing, or what it last said.', {
  cases: ask(
    [...[...WAITING, ...FAILED, ...RUNNING, ...WITH_SUBAGENTS, ...LIMITED, ...AT_REST].map(asked(true)), ...OFFLINE.map(asked(false))],
    ({ session: of, online, now }) => {
      const line = () => activityLine(of, online, now);
      const tone = line().lead?.tone;
      return {
        lead: tone && { tone, text: words(() => line().lead?.text ?? '') },
        text: words(() => line().text),
      };
    },
  ),
});
