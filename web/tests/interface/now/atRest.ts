/** An agent that is not at work: what keeps it from going on, or no line at all. */
import type { Session } from '../../../src/protocol/types';
import { approval, asked, numbered, question, said, tool, running, type Event } from '../events';
import { sessionWith } from '../protocol';
import type { Conversation } from './line';

const NOW = 100_000;

const line = (name: string, session: Partial<Session>, more: Partial<Conversation> & { asks?: Event[] } = {}): Conversation => ({
  name,
  events: more.events ?? numbered(asked('u1'), ...(more.asks ?? [])),
  session: sessionWith({ agent: 'claude', ...session }),
  online: more.online ?? true,
  device: more.device,
  requestAtEnd: more.requestAtEnd,
  now: NOW,
});

const TERMINAL = { control: 'terminal' } as const;
const OFFLINE = { online: false, device: 'mac-studio' };

export const atRest: readonly Conversation[] = [
  line('an approval that no card shows', { state: 'needs_approval' }, { asks: [said('a1')] }),
  line('an approval right above the line, which is only heard then', { state: 'needs_approval' }, {
    asks: [approval('ap')],
    requestAtEnd: true,
  }),
  line('an approval while a step has not ended', { state: 'needs_approval', turn: { turn_id: 't', started_at: 2000 } }, {
    asks: [tool('s1', 'shell', 'npm ci', running(5000)), approval('ap'), said('a1')],
  }),
  line('a question that no card shows', { state: 'needs_input' }, { asks: [said('a1')] }),
  line('a question right above the line', { state: 'needs_input' }, { asks: [question('qu')], requestAtEnd: true }),
  line('an approval in a terminal', { state: 'needs_approval', ...TERMINAL }, { asks: [said('a1')] }),
  line('an approval in a terminal, right above the line', { state: 'needs_approval', ...TERMINAL }, {
    asks: [approval('ap')],
    requestAtEnd: true,
  }),
  line('a session that is starting', { state: 'starting' }, { events: [] }),
  line('an agent nobody here has heard of that is starting', { state: 'starting', agent: 'orbiter' }, { events: [] }),
  line('a session that was closed', { state: 'stopped' }),
  line('an error, and why', { state: 'error', state_detail: 'the CLI exited with 1' }),
  line('an error nobody has words for', { state: 'error' }),
  line('an error whose words are empty', { state: 'error', state_detail: '' }),
  line('a session at rest has no line', { state: 'idle' }, { asks: [said('a1')] }),
  line('a terminal at rest, which is only heard', { state: 'readonly', ...TERMINAL }, { asks: [said('a1')] }),
  line('a computer that is offline', { state: 'running', turn: { turn_id: 't', started_at: 2000 } }, OFFLINE),
  line('a computer that is offline, with a request right above the line', { state: 'needs_approval' }, {
    ...OFFLINE,
    asks: [approval('ap')],
    requestAtEnd: true,
  }),
  line('a computer that is offline, whose terminal holds the session', { state: 'running', ...TERMINAL }, OFFLINE),
  line('a computer that is offline and whose name is not known', { state: 'idle' }, { online: false }),
];
