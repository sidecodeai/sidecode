import { useDevices } from '../../stores/devices';
import { useSessions } from '../../stores/sessions';
import { strings } from '../../strings';
import type { Narrowing } from './useSessionGroups';

export interface EmptyWords {
  /** What is the case. */
  title: string;
  /** What to do next. */
  hint: string;
  /** Whether a search or a filter left nothing, rather than there being nothing. */
  narrowed: boolean;
}

/**
 * Why a list has no rows, or null while the sessions or the computers have not
 * been read. A search answers first. A status alone has one way back, All
 * states; beside an agent or a device it is the pair that matched nothing, and
 * neither is to blame.
 */
export function useEmptyWords(
  query: string,
  { deviceFilter = null, statusFilter = 'all' }: Narrowing = {},
): EmptyWords | null {
  const agentFilter = useSessions((s) => s.agentFilter);
  const loaded = useSessions((s) => s.loaded);
  const paired = useDevices((s) => (s.loaded ? s.devices.length > 0 : null));
  const { sessions, devices } = strings;
  if (!loaded || paired === null) return null;
  if (query !== '') {
    return { title: sessions.noMatches, hint: sessions.noMatchesHint, narrowed: true };
  }
  if (agentFilter !== null || deviceFilter !== null) {
    return { title: sessions.noFilterMatches, hint: sessions.filterEmptyHint, narrowed: true };
  }
  if (statusFilter !== 'all') {
    return { title: sessions.noStatusMatches, hint: sessions.statusEmptyHint, narrowed: true };
  }
  const { empty, emptyHint } = paired ? sessions : devices;
  return { title: empty, hint: emptyHint, narrowed: false };
}
