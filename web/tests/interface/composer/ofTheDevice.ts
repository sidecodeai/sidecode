/** Sessions the device runs, which take whatever is typed. */
import type { SessionState } from '../../../src/protocol/types';
import { claude, claudeSteered, codex } from './agents';
import { held, unknown } from './moment';

const HIBERNATING = 'hibernating' as SessionState;

const ofClaude = held('remote', claude);
const ofCodex = held('remote', codex);

const written = { drafted: true, ready: true };

const atRest = [
  ofClaude('at rest, with nothing written', 'idle'),
  ofClaude('at rest, with something to send', 'idle', written),
  ofClaude('at rest, with something that cannot go yet', 'idle', { drafted: true }),
  ofClaude('after an error', 'error'),
  ofClaude('a session that was closed', 'stopped', written),
  held('none', claude)('a session nobody has open', 'idle'),
  ofClaude('a state nobody here has heard of', HIBERNATING),
  unknown('remote', 'cursor')('an agent nobody here has heard of', 'idle'),
];

const inTurn = [
  ofClaude('a turn that is starting', 'starting'),
  ofClaude('a turn under way, and an agent that reads the next message when it ends', 'running'),
  ofClaude('a turn under way, with something to send, which stops nothing', 'running', written),
  ofClaude('a turn under way, with something that cannot go yet', 'running', { drafted: true }),
  held('remote', claudeSteered)("a message reaches the turn only of a terminal's session, and this is the device's", 'running'),
  ofCodex('a turn under way, and an agent that reads the next message in it', 'running'),
  ofCodex('a message out of the queue goes back into it, whatever the agent reads in a turn', 'running', { ...written, editing: true }),
  unknown('remote', 'codex')('a turn under way, before the device has said what its agents can do', 'running'),
];

const waiting = [
  ofClaude('an approval waits', 'needs_approval'),
  ofClaude('an approval waits, and there is something to send', 'needs_approval', written),
  ofClaude('an approval waits, and the field holds a message out of the queue', 'needs_approval', { ...written, editing: true }),
  ofClaude('a question waits for this field', 'needs_input', { answering: true }),
  ofClaude('a question waits for this field, which holds the answer', 'needs_input', { ...written, answering: true }),
  ofClaude('a question waits, and what is written answers only a part of it', 'needs_input', { answering: true, drafted: true }),
  ofClaude('a question waits that was answered on its card, and nothing is written', 'needs_input', { answering: true, ready: true }),
  ofClaude('a question waits, and not for this field', 'needs_input'),
  ofCodex('a question waits, not for this field, and the agent reads the next message in the turn', 'needs_input'),
];

const offline = [
  ofClaude('its computer is offline, at rest', 'idle', { online: false }),
  ofClaude('its computer is offline, with something written', 'idle', { online: false, drafted: true }),
  ofClaude('its computer is offline, last heard of at work', 'running', { online: false }),
  ofClaude('its computer is offline, and a question waited for this field', 'needs_input', { online: false, answering: true }),
];

export const ofTheDevice = [...atRest, ...inTurn, ...waiting, ...offline];
