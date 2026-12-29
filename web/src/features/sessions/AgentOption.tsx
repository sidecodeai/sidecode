import { AgentLogo } from '../../components/AgentLogo';
import { agentLabel } from '../../strings';

/**
 * One agent in a list that has room for its name: the logo, then the name
 * (`docs/DESIGN.md` § "Agents").
 */
export function AgentOption({ agent }: { agent: string }) {
  return (
    <span className="agent-option">
      <AgentLogo agent={agent} tint />
      {agentLabel(agent)}
    </span>
  );
}
