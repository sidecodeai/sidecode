/** An agent at work: the step it is on, and for how long. */
import type { Session } from '../../../src/protocol/types';
import { asked, numbered, running, said, thought, tool, under, unheardOf, type Event } from '../events';
import { sessionWith } from '../protocol';
import type { Conversation } from './line';

const NOW = 100_000;
const SECOND = 1000;

/** At work on a turn that began a second after its message. */
const AT_WORK = sessionWith({ agent: 'claude', state: 'running', turn: { turn_id: 't', started_at: 2000 } });
const IN_TERMINAL = sessionWith({ agent: 'claude', state: 'running', control: 'terminal' });

interface More {
  readonly session?: Session;
  readonly lostSince?: number;
}

/** The person has asked for something, and this came after it. */
const working = (name: string, events: readonly Event[], { session = AT_WORK, lostSince }: More = {}): Conversation => ({
  name,
  events: numbered(asked('u1'), ...events),
  session,
  online: true,
  lostSince,
  now: NOW,
});

const since = (seconds: number): Event => running(NOW - seconds * SECOND);
/** A command under way, and what the agent says it is for. */
const saying = (command: string, description: string): Event =>
  tool('s1', 'shell', command, { ...since(12), input: { command, description } });

const steps = [
  working('a command, and how long it has taken', [tool('s1', 'shell', 'npm test', since(12))]),
  working('a command of more than a minute', [tool('s1', 'shell', 'npm test', since(72))]),
  working('a command in its first second, which is not counted', [tool('s1', 'shell', 'npm test', since(0.4))]),
  working('a command whose first line does not say what it is', [
    tool('s1', 'shell', 'cd web && \\', { ...since(12), input: { command: 'cd web && \\\n  npm test' } }),
  ]),
  working('a command in the words of the agent', [saying('cd gateway && uv run pytest tests/auth', 'Run the full auth suite')]),
  working('a command in Chinese words', [saying('uv run pytest tests/auth', '跑一遍登录的测试')]),
  working('a command in Chinese words that say it goes on', [saying('npm run dev', '在后台启动服务')]),
  working('a file that is changed', [tool('e1', 'edit', 'auth/session.py', since(5))]),
  working('files of which the device names one', [tool('r1', 'read', 'src/a.py +2 more', since(5))]),
  working('a page', [tool('w1', 'web', 'https://docs.pytest.org/en/stable/', since(5))]),
  working('a to-do list, which is not named', [tool('l1', 'todo', '3 items', since(5))]),
  working('a kind of tool nobody here has heard of', [{ ...tool('x1', 'hologram', '', since(5)), tool: 'mcp__stage__project' }]),
  working('a sub-agent, and not each step it takes', [
    tool('task', 'subagent', 'Audit clocks', since(8)),
    under('task', tool('in1', 'read', 'clock.py', since(2))),
  ]),
  working('of two calls at once the one that began last', [
    tool('r1', 'read', 'a.py', since(9)),
    tool('s1', 'shell', 'npm test', since(5)),
  ]),
  working('the other one once that has ended', [
    tool('r1', 'read', 'a.py', since(9)),
    tool('s1', 'shell', 'npm test'),
  ]),
];

const between = [
  working('thinking', [thought('th1', { done: false, ts: NOW - 3 * SECOND })]),
  working('writing its reply', [said('a1', 'The cause', { done: false, ts: NOW - 2 * SECOND })]),
  working('a reply before its first word', [said('a1', '', { done: false, ts: NOW - 2 * SECOND })]),
  working('between two steps it thinks about the next one', [tool('r1', 'read', 'a.py', { ts: NOW - 5 * SECOND })]),
  working('an event of a kind nobody here has heard of behind the last step', [
    tool('r1', 'read', 'a.py', { ts: NOW - 5 * SECOND }),
    unheardOf('x', { ts: NOW - 2 * SECOND }),
  ]),
  working('nothing but the message so far', []),
  working('a step of an earlier turn, which a Stop left without an end', [
    tool('old', 'shell', 'sleep 999', running(1500)),
    asked('u2', 'again', { ts: NOW - SECOND }),
  ], { session: { ...AT_WORK, turn: { turn_id: 't2', started_at: NOW - SECOND } } as Session }),
  working('a message read in the middle of the turn, behind a step that goes on', [
    tool('s1', 'shell', 'npm test', since(12)),
    asked('steered', 'and lint it', { ts: NOW - 3 * SECOND }),
  ]),
  { ...working('a conversation that is not read yet', []), events: [] },
  {
    ...working('a turn the device started once the usage limit reset', []),
    events: numbered({ kind: 'turn_started', turn_id: 't', trigger: 'resume' }),
  },
];

const elsewhere = [
  working('a connection that was lost: no time is counted from there', [tool('s1', 'shell', 'npm test', since(75))], {
    lostSince: NOW - 60 * SECOND,
  }),
  working('a connection that was lost in the first second of a step', [tool('s1', 'shell', 'npm test', since(60.4))], {
    lostSince: NOW - 60 * SECOND,
  }),
  working('a terminal that is mirrored without its turns', [tool('r1', 'read', 'a.py', since(5))], { session: IN_TERMINAL }),
  working('an agent nobody here has heard of', [thought('th1', { done: false, ts: NOW - 3 * SECOND })], {
    session: { ...AT_WORK, agent: 'orbiter' },
  }),
];

export const atWork: readonly Conversation[] = [...steps, ...between, ...elsewhere];
