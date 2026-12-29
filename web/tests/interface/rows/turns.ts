/** Whether a turn is under way, and since when. */
import { ask } from '../cases';
import { turnSince } from '../../../src/features/chat/turnUnderWay';
import type { Session, SessionState } from '../../../src/protocol/types';
import { sessionWith } from '../protocol';

const STARTED = 7000;

const session = (state: SessionState, more: Partial<Session> = {}): Session => sessionWith({ state, ...more });
const begun = (state: SessionState): Session => session(state, { turn: { turn_id: 't', started_at: STARTED } });

export const turns = ask(
  [
    { name: 'an agent at work', session: begun('running'), online: true },
    { name: 'an approval that waits belongs to the turn', session: begun('needs_approval'), online: true },
    { name: 'a turn the device reports whatever the state is', session: begun('idle'), online: true },
    { name: 'a terminal that is mirrored without its turns', session: session('running', { control: 'terminal' }), online: true },
    { name: 'an approval in such a terminal', session: session('needs_approval', { control: 'terminal' }), online: true },
    { name: 'a question in such a terminal', session: session('needs_input', { control: 'terminal' }), online: true },
    { name: 'a terminal at rest', session: session('readonly', { control: 'terminal' }), online: true },
    { name: 'a session at rest', session: session('idle'), online: true },
    { name: 'a session that is starting', session: session('starting'), online: true },
    { name: 'a session that went wrong', session: session('error'), online: true },
    { name: 'a session that was closed', session: session('stopped'), online: true },
    { name: 'a computer that is offline, of which nothing is known', session: begun('running'), online: false },
  ],
  ({ session: of, online }) => {
    const since = turnSince(of, online);
    // What the device does not say, the app has as Infinity.
    return { turn: since === null ? undefined : { since: Number.isFinite(since) ? since : undefined } };
  },
);
