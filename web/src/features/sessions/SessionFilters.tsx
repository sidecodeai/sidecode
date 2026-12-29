import { STATUS_FILTERS, type StatusFilter } from '../../components/statusFilter';
import { useDevices } from '../../stores/devices';
import { selectAgents, useSessions } from '../../stores/sessions';
import { agentLabel, strings } from '../../strings';
import { AgentOption } from './AgentOption';
import { FilterWord } from './FilterWord';
import { useSettledSessions } from './useSessionGroups';

interface Props {
  /** The device the page is narrowed to, which is the page's own: no other list shares it. */
  deviceFilter: string | null;
  onDeviceFilter: (deviceId: string | null) => void;
}

/** What the Sessions page can be narrowed by: a status, an agent, a device. */
export function SessionFilters({ deviceFilter, onDeviceFilter }: Props) {
  return (
    <div className="sessions-filters">
      <ByStatus />
      <ByAgent />
      <ByDevice chosen={deviceFilter} onChoose={onDeviceFilter} />
    </div>
  );
}

function ByStatus() {
  const chosen = useSessions((s) => s.statusFilter);
  const choose = useSessions((s) => s.setStatusFilter);
  const words: Record<StatusFilter, string> = {
    all: strings.sessions.allStates,
    running: strings.sessions.statusRunning,
    waiting: strings.sessions.statusWaiting,
    ended: strings.sessions.statusEnded,
  };
  return (
    <FilterWord
      name={strings.sessions.statusFilter}
      none={words.all}
      choices={STATUS_FILTERS.filter((id) => id !== 'all').map((id) => ({ id, word: words[id] }))}
      chosen={chosen === 'all' ? null : chosen}
      onChoose={(id) => choose((id ?? 'all') as StatusFilter)}
    />
  );
}

/** One agent leaves nothing to choose, but a filter that is on can always be taken off. */
function ByAgent() {
  const present = selectAgents(useSettledSessions());
  const chosen = useSessions((s) => s.agentFilter);
  const choose = useSessions((s) => s.setAgentFilter);
  if (present.length < 2 && chosen === null) return null;
  // The last session of the agent the list is narrowed to can go.
  const agents = chosen === null || present.includes(chosen) ? present : [...present, chosen].sort();
  return (
    <FilterWord
      name={strings.sessions.agentFilter}
      none={strings.sessions.allAgents}
      choices={agents.map((agent) => ({
        id: agent,
        word: agentLabel(agent),
        label: <AgentOption agent={agent} />,
      }))}
      chosen={chosen}
      onChoose={choose}
    />
  );
}

function ByDevice({
  chosen,
  onChoose,
}: {
  chosen: string | null;
  onChoose: (deviceId: string | null) => void;
}) {
  const devices = useDevices((s) => s.devices);
  return (
    <FilterWord
      name={strings.sessions.deviceFilter}
      none={strings.sessions.allDevices}
      choices={devices.map((device) => ({ id: device.device_id, word: device.name }))}
      chosen={chosen}
      onChoose={onChoose}
    />
  );
}
