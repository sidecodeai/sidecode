import { ask, casesFile } from './cases';
import { sessionRing } from '../../src/components/sessionRing';
import type { SessionActivity, SessionState } from '../../src/protocol/types';
import { activity, sessionWith } from './protocol';

const HIBERNATING = 'hibernating' as SessionState;
const DREAMING = 'dream' as SessionActivity['kind'];

casesFile('rings', "Which ring an agent's mark wears, by the state of its session.", {
  cases: ask(
    [
      { name: 'a session that is starting', session: sessionWith({ state: 'starting' }), online: true },
      { name: 'a turn under way', session: sessionWith({ state: 'running' }), online: true },
      { name: 'an approval that waits', session: sessionWith({ state: 'needs_approval' }), online: true },
      { name: 'a question that waits', session: sessionWith({ state: 'needs_input' }), online: true },
      { name: 'a session in error', session: sessionWith({ state: 'error' }), online: true },
      { name: 'a session at rest', session: sessionWith({ state: 'idle' }), online: true },
      { name: 'a session its terminal holds', session: sessionWith({ state: 'readonly' }), online: true },
      { name: 'a session that was closed', session: sessionWith({ state: 'stopped' }), online: true },
      {
        name: 'at rest after a turn that failed',
        session: sessionWith({ state: 'idle', activity: activity('failed') }),
        online: true,
      },
      {
        name: 'in its terminal after a turn that failed',
        session: sessionWith({ state: 'readonly', activity: activity('failed') }),
        online: true,
      },
      {
        name: 'at rest after a reply',
        session: sessionWith({ state: 'idle', activity: activity('reply') }),
        online: true,
      },
      {
        name: 'at rest after a turn the usage limit ended',
        session: sessionWith({ state: 'idle', activity: activity('limit') }),
        online: true,
      },
      {
        name: 'closed after a turn that failed',
        session: sessionWith({ state: 'stopped', activity: activity('failed') }),
        online: true,
      },
      {
        name: 'at work again after a turn that failed',
        session: sessionWith({ state: 'running', activity: activity('failed') }),
        online: true,
      },
      { name: 'offline, last heard of at work', session: sessionWith({ state: 'running' }), online: false },
      { name: 'offline, last heard of waiting', session: sessionWith({ state: 'needs_approval' }), online: false },
      { name: 'offline, last heard of in error', session: sessionWith({ state: 'error' }), online: false },
      {
        name: 'offline, at rest after a turn that failed',
        session: sessionWith({ state: 'idle', activity: activity('failed') }),
        online: false,
      },
      {
        name: 'a state nobody here has heard of',
        session: sessionWith({ state: HIBERNATING }),
        online: true,
      },
      {
        name: 'an activity nobody here has heard of',
        session: sessionWith({ state: 'idle', activity: activity(DREAMING) }),
        online: true,
      },
    ],
    ({ session, online }) => ({ ring: sessionRing(session, online) }),
  ),
});
