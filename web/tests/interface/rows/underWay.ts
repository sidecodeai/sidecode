/** The step the agent is at, which Simple tells at the end of the transcript, and steps nothing ever ended. */
import { asked, running, said, thought, tool, turnEnded, under, type Event } from '../events';
import { conversation } from './conversation';

/** The turn began right after the first message, and it is twelve seconds since the fifth. */
const AT_WORK = { turn: { since: 1500 }, now: 17_000 };
const DETAILED = { ...AT_WORK, detail: 'detailed' } as const;

const twoCalls = (shell: Event): Event[] => [
  asked('u1'),
  tool('r1', 'read', 'a.py'),
  tool('s1', 'shell', 'pytest', shell),
  tool('r2', 'read', 'b.py'),
];
const described = (description: string): Event => ({ ...running(5000), input: { command: 'pytest', description } });

const stopped = [asked('u0'), tool('s1', 'shell', 'sleep 999', running(1200)), turnEnded('interrupted')];
const steered = [asked('u1'), tool('s1', 'shell', 'pytest', running(2000)), asked('steered', 'and lint it')];

export const underWay = [
  conversation('a step under way has no row yet', [asked('u1'), tool('r1', 'read', 'a.py'), tool('r2', 'read', 'b.py', running(5000))], AT_WORK),
  conversation('once it is done it joins the row before it', [asked('u1'), tool('r1', 'read', 'a.py'), tool('r2', 'read', 'b.py')], AT_WORK),
  conversation('thinking that goes on has no row either', [asked('u1'), thought('th1', { done: false })], AT_WORK),
  conversation('a reply that is being written is drawn as it comes', [asked('u1'), said('a1', 'The cause', { done: false })], AT_WORK),
  conversation('a reply before its first word is not drawn', [asked('u1'), said('a1', '', { done: false })], AT_WORK),
  conversation('two calls at once: the one under way parts the others already', twoCalls(running(5000)), AT_WORK),
  conversation('the same once both have ended, and no row was torn in two', twoCalls({}), AT_WORK),
  conversation('a step the reader opened stays where it is while it runs', [asked('u1'), tool('s1', 'shell', 'pytest', running(5000))], {
    ...AT_WORK,
    opened: [2],
  }),
  conversation('the same in its first second, which is not counted', [asked('u1'), tool('s1', 'shell', 'pytest', running(16_400))], {
    ...AT_WORK,
    opened: [2],
  }),
  conversation('a command under way in the words of the agent', [asked('u1'), tool('s1', 'shell', 'pytest', described('Run the auth tests'))], DETAILED),
  conversation('a command under way in Chinese words', [asked('u1'), tool('s1', 'shell', 'pytest', described('跑完整的认证测试'))], DETAILED),
  conversation('a command under way in Chinese words that say so', [asked('u1'), tool('s1', 'shell', 'pytest', described('在后台启动服务'))], DETAILED),
  conversation('files under way, of which the device names one', [asked('u1'), tool('r1', 'read', 'src/a.py +2 more', running(5000))], DETAILED),
  conversation('at Detailed a step has a row from the start', [asked('u1'), tool('r1', 'read', 'a.py'), tool('r2', 'read', 'b.py', running(5000))], DETAILED),
  conversation('thinking at Detailed', [asked('u1'), thought('th1', { done: false })], DETAILED),
  conversation(
    'a sub-agent under way at Detailed, with what it did so far',
    [asked('u1'), tool('task', 'subagent', 'Audit clocks', running(5000)), under('task', tool('in1', 'read', 'clock.py'))],
    DETAILED,
  ),
  conversation('a step a Stop cut short, with no turn under way', stopped),
  conversation('the same once the next turn is', stopped, { turn: { since: 3000 }, now: 17_000 }),
  conversation('a step of the turn before, which never ended', [...stopped.slice(0, 2), asked('u1')], { turn: { since: 9000 }, now: 17_000 }),
  conversation('a step cut short by a lost connection: its computer is offline', [asked('u1'), tool('s1', 'shell', 'pytest', running(2000))]),
  conversation('two steps of one kind that were cut short together', [
    asked('u1'),
    tool('r1', 'read', 'a.py', running(2000)),
    tool('r2', 'read', 'b.py', running(2000)),
  ]),
  conversation('a message read in the middle of the turn, behind a step that goes on', steered, AT_WORK),
  conversation('the same at Detailed', steered, DETAILED),
  conversation(
    'a terminal whose turns have no beginning: what follows the message is under way',
    [asked('u1'), tool('s1', 'shell', 'pytest', running(2000))],
    { detail: 'detailed', turn: {}, now: 17_000 },
  ),
  conversation('the same, and what is before the message is not', steered, { detail: 'detailed', turn: {}, now: 17_000 }),
];
