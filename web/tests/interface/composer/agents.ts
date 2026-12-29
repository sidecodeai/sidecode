/**
 * What the field and its button have to know of an agent: what it can do, and
 * how much of that reaches a session its terminal shares with the device.
 */
import type { AgentInfo } from '../../../src/protocol/types';

const agentWith = (fields: Partial<AgentInfo>): AgentInfo => fields as AgentInfo;

/** A40: the device types `/model` and `/effort` into the terminal, and nothing else. */
export const claude = agentWith({
  agent: 'claude',
  capabilities: ['interrupt', 'takeover'],
  shared_interrupt: true,
  shared_settings: true,
  shared_settings_keys: ['model', 'effort'],
  shared_attachments: true,
});

/** A51: the device hands a message to the turn that its terminal began. */
export const claudeSteered: AgentInfo = { ...claude, shared_steer: true };

/** A device that is not set up to join Claude's terminals. */
export const claudeAlone = agentWith({ agent: 'claude', capabilities: ['interrupt', 'takeover'] });

export const codex = agentWith({
  agent: 'codex',
  capabilities: ['interrupt', 'steer'],
  shared_interrupt: true,
  shared_settings: true,
  shared_attachments: true,
});

/** It can be told to stop only where it runs, and changes one thing in a terminal. */
export const cursor = agentWith({
  agent: 'cursor',
  capabilities: [],
  shared_interrupt: true,
  shared_settings: true,
  shared_settings_keys: ['speed'],
});
