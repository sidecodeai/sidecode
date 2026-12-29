import { AgentLogo } from '../../../components/AgentLogo';
import { cx } from '../../../lib/cx';
import type { AgentInfo } from '../../../protocol/types';
import { useStart } from '../../../stores/start';
import { agentLabel, strings } from '../../../strings';

/**
 * The computer's agents, side by side and as many rows as they need. One that
 * is not installed there stays in the row, faded, and says so. Picking another
 * leaves what was written alone.
 */
export function AgentPills({
  agents,
  chosen,
  disabled,
}: {
  agents: AgentInfo[];
  chosen: string | null;
  disabled: boolean;
}) {
  return (
    <div className="start-agents" role="radiogroup" aria-label={strings.newSession.agent}>
      {agents.map(({ agent, available }) => (
        <label
          key={agent}
          className={cx('start-agent glass', !available && 'absent')}
          title={available ? undefined : strings.start.notInstalled}
        >
          <input
            type="radio"
            name="start-agent"
            className="sr-only"
            checked={agent === chosen}
            disabled={disabled || !available}
            onChange={() => useStart.getState().pickAgent(agent)}
          />
          <AgentLogo agent={agent} tint />
          <span>{agentLabel(agent)}</span>
          {available ? null : <span className="start-agent-why">{strings.start.notInstalled}</span>}
        </label>
      ))}
    </div>
  );
}
