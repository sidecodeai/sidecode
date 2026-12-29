/** Which steps share a row, and what parts them. */
import { approval, asked, question, said, thought, tool, turnEnded, under, unheardOf, type Event } from '../events';
import { conversation } from './conversation';

/** Two files that were read, with something between them. */
const around = (name: string, between: Event) =>
  conversation(name, [tool('r1', 'read', 'a.py'), between, tool('r2', 'read', 'b.py')]);

const slashCommand: Event = { ...tool('x', 'other', '/usage'), tool: '/usage' };

const KINDS = ['shell', 'read', 'edit', 'search', 'web', 'subagent', 'todo', 'mcp', 'other', 'hologram'];

const subAgent = [
  tool('task', 'subagent', 'Audit clocks'),
  under('task', tool('in1', 'read', 'clock.py')),
  under('task', tool('deeper', 'subagent', 'Look closer')),
  under('deeper', tool('in2', 'shell', 'ls')),
  under('task', said('in3')),
  under('task', approval('ap')),
  tool('task2', 'subagent', 'Fix them'),
];

const ofEveryKind = [
  thought('th1'),
  thought('th2'),
  tool('r1', 'read', 'a.py'),
  asked('ag', 'reporting back', { source: 'agent' }),
  tool('r2', 'read', 'b.py'),
];

export const grouping = [
  conversation('neighbours of one kind share a row, and another kind parts them', [
    asked('u1'),
    thought('th1'),
    thought('th2'),
    tool('r1', 'read', 'a.py'),
    tool('r2', 'read', 'b.py'),
    tool('r3', 'read', 'c.py'),
    tool('s1', 'shell', 'pytest'),
    tool('r4', 'read', 'd.py'),
    said('a1'),
  ]),
  conversation('writing a file changes it, as an edit does', [
    tool('e1', 'edit', 'a.py'),
    tool('w1', 'write', 'b.py'),
    tool('e2', 'edit', 'c.py'),
  ]),
  conversation('every kind of tool there is, and one nobody here has heard of', KINDS.map((kind, index) => tool(kind, kind, `x${index + 1}`))),
  around('a reply between two steps', said('x')),
  around('a message between two steps', asked('x')),
  around('a notice between two steps', { kind: 'notice', block_id: 'x', level: 'info', text: 'reconnected' }),
  around('an error between two steps', { kind: 'error', block_id: 'x', message: 'boom' }),
  around('an approval between two steps', approval('x')),
  around('a question between two steps', question('x')),
  around('a slash command between two steps, which is no step of the agent', slashCommand),
  around('the end of a turn between two steps, which draws nothing', turnEnded('completed')),
  around('an event of a kind nobody here has heard of between two steps, which draws nothing', unheardOf('x')),
  around('a Stop between two steps', turnEnded('interrupted')),
  around('a message of another agent between two steps, which Simple leaves out', asked('x', 'reporting back', { source: 'agent' })),
  around('a reply before its first word between two steps', said('x', '', { done: false })),
  conversation('what a sub-agent did is inside its step, and what waits for the person comes out', subAgent),
  conversation('the same at Detailed, where the request stays inside', subAgent, { detail: 'detailed' }),
  conversation('a sub-agent that has only begun to speak', [
    tool('task', 'subagent', 'Audit clocks'),
    under('task', said('in1', '', { done: false })),
  ]),
  conversation('steps and the message of another agent at Simple', ofEveryKind),
  conversation('the same at Detailed, a row for each of them', ofEveryKind, { detail: 'detailed' }),
  conversation('a message on its way, behind everything the device sent', [tool('r1', 'read', 'a.py')], {
    sending: [{ id: 'req', text: 'hi' }],
  }),
  conversation('two messages on their way', [asked('u1'), said('a1')], {
    sending: [
      { id: 'req1', text: 'and the docs' },
      { id: 'req2', text: 'and the tests' },
    ],
  }),
  conversation('nothing at all', []),
];

/** What ends the transcript: the last line of it does not repeat what a card has just said. */
export const requests = [
  conversation('an approval that waits, as the last thing there is', [asked('u1'), approval('ap')]),
  conversation('a question that waits, as the last thing there is', [asked('u1'), question('qu')]),
  conversation('an approval that waits, and behind it an event of a kind nobody here has heard of', [
    asked('u1'),
    approval('ap'),
    unheardOf('x'),
  ]),
  conversation('an approval that was given', [
    asked('u1'),
    approval('ap', { status: 'resolved', decision: { option_id: 'allow', by: 'remote' } }),
  ]),
  conversation('an approval with a reply behind it', [asked('u1'), approval('ap'), said('a1')]),
  conversation('an approval with a message on its way behind it', [asked('u1'), approval('ap')], {
    sending: [{ id: 'req', text: 'and hurry' }],
  }),
  conversation(
    "a sub-agent's approval at Detailed, the last thing under its step",
    [
      asked('u1'),
      tool('task', 'subagent', 'Audit clocks'),
      under('task', tool('in1', 'read', 'clock.py')),
      under('task', tool('in2', 'search', 'utcnow')),
      under('task', approval('ap')),
    ],
    { detail: 'detailed' },
  ),
];
