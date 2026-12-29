import type { CreateSessionParams } from '../../../protocol/frames';
import type { AgentInfo, Device } from '../../../protocol/types';
import type { StartChoices } from '../../../stores/start';
import type { PickedOptions } from '../../chat/OptionPickers';

/** The agent a new session starts with, and what it runs with. */
export interface StartAgent {
  agent: AgentInfo;
  /** What the person chose, and the agent's own default for the rest. */
  options: PickedOptions;
}

/**
 * The agent picked, else the computer's first that is installed. A picked one
 * the computer does not have gives way, and is there again on one that has it.
 * Null for a computer that lists no agents.
 */
export function startAgent({ agents }: Device, choices: StartChoices): StartAgent | null {
  const installed = agents.filter((a) => a.available);
  const agent = installed.find((a) => a.agent === choices.agent) ?? installed[0] ?? agents[0];
  if (agent === undefined) return null;
  const chosen = agent.agent === choices.agent ? choices.options : {};
  return {
    agent,
    options: {
      model: chosen.model ?? agent.default_model,
      effort: chosen.effort ?? agent.default_effort,
      permission_mode: chosen.permission_mode ?? agent.default_permission_mode,
      // A21: null is the standard speed.
      speed: chosen.speed ?? null,
    },
  };
}

/** What `session.create` is asked with. A setting nothing is known of is left to the agent. */
export function createParams(
  deviceId: string,
  { agent, options }: StartAgent,
  cwd: string,
  worktree: boolean,
): CreateSessionParams {
  const { model, effort, permission_mode, speed } = options;
  return {
    device_id: deviceId,
    agent: agent.agent,
    cwd,
    ...(model ? { model } : {}),
    ...(permission_mode ? { permission_mode } : {}),
    ...(effort ? { effort } : {}),
    ...(speed ? { speed } : {}),
    ...(worktree ? { worktree: true } : {}),
  };
}
