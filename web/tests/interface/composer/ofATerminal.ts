/** Sessions a terminal has to itself, or shares with the device. */
import { claude, claudeAlone, claudeSteered, codex, cursor } from './agents';
import { held, unknown } from './moment';

const inTerminal = held('terminal', claude);
const shared = held('shared', claude);

const alone = [
  inTerminal('its terminal has it, at rest', 'readonly'),
  inTerminal('its terminal has it, at work: only the terminal can stop the turn', 'running'),
  inTerminal('its terminal has it, and an approval waits there', 'needs_approval'),
  held('terminal', codex)('its terminal has it, and the agent cannot be taken over', 'readonly'),
  unknown('terminal', 'claude')('its terminal has it, before the device has said what its agents can do', 'readonly'),
  inTerminal('its terminal has it, and the computer is offline', 'running', { online: false }),
];

const both = [
  shared('shared with its terminal, at rest', 'idle'),
  shared('shared with its terminal, at work', 'running'),
  shared('shared with its terminal, with something to send', 'running', { drafted: true, ready: true }),
  held('shared', claudeSteered)('shared with its terminal, and the device hands messages to the turn', 'running'),
  held('shared', claudeAlone)('shared by a device that passes nothing on but words', 'running'),
  held('shared', codex)('shared with its terminal, and everything can be changed from here', 'running'),
  held('shared', cursor)('an attachment that says it can stop an agent that cannot be stopped', 'running'),
  unknown('shared', 'claude')('shared with its terminal, before the device has said what its agents can do', 'running'),
  shared('shared with its terminal, and an approval waits', 'needs_approval'),
  shared('shared with its terminal, and the computer is offline', 'running', { online: false }),
];

export const ofATerminal = [...alone, ...both];
