import { AgentLogo } from './AgentLogo';
import { MarkDisc, type MarkDiscProps } from './MarkDisc';

/** An agent's mark on its disc, and around it what the agent is doing (`sessionRing`). */
export function AgentDisc({ agent, ...disc }: MarkDiscProps & { agent: string }) {
  return (
    <MarkDisc {...disc}>
      <AgentLogo agent={agent} tint />
    </MarkDisc>
  );
}
