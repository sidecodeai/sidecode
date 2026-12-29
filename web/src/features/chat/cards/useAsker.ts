import { useDevices } from '../../../stores/devices';
import { useSessions } from '../../../stores/sessions';
import { agentLabel, strings } from '../../../strings';

export interface Asker {
  /** The agent, by the name it goes by. */
  who: string;
  device: string | null;
  /** The session's folder. */
  cwd: string | null;
}

/** Who asks, and where: what a card says around the request itself. */
export function useAsker(sessionKey: string): Asker {
  const agent = useSessions((s) => s.sessions[sessionKey]?.agent);
  const cwd = useSessions((s) => s.sessions[sessionKey]?.cwd ?? null);
  const deviceId = useSessions((s) => s.sessions[sessionKey]?.device_id);
  const device = useDevices((s) => s.devices.find((d) => d.device_id === deviceId)?.name ?? null);
  return { who: agent ? agentLabel(agent) : strings.newSession.agent, device, cwd };
}
