/** How the device's events become the blocks that rows are made of. */
import { asked, running, said, tool, type Event } from '../events';
import { conversation } from './conversation';

/** What the device says of the session, not of the conversation. */
const ofTheSession: Event[] = [
  { kind: 'status', state: 'running' },
  { kind: 'meta', title: 'Auth tests' },
  { kind: 'queue', pending: [] },
  { kind: 'todos', items: [] },
  { kind: 'turn_started', turn_id: 't', trigger: 'remote' },
];

export const blocks = [
  conversation('what is said of the session draws nothing between two steps', [
    tool('r1', 'read', 'a.py'),
    ...ofTheSession,
    tool('r2', 'read', 'b.py'),
  ]),
  conversation('a step that ended behind a reply keeps its place', [
    asked('u1'),
    tool('s1', 'shell', 'pytest', running(2000)),
    said('a1', 'Meanwhile, the docs.'),
    tool('s1', 'shell', 'pytest', { first_seq: 2, summary: '100 passed' }),
  ]),
  conversation('the same read from history, which has only the last of its events', [
    asked('u1'),
    said('a1', 'Meanwhile, the docs.', { seq: 3 }),
    tool('s1', 'shell', 'pytest', { seq: 4, first_seq: 2, summary: '100 passed' }),
  ]),
  conversation('a reply that comes in pieces is one block', [
    asked('u1'),
    { kind: 'assistant_text', block_id: 'a1', delta: 'The ', done: false },
    { kind: 'assistant_text', block_id: 'a1', first_seq: 2, delta: 'cause', done: true },
    tool('r1', 'read', 'a.py'),
  ]),
];
