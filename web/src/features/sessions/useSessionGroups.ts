import { useMemo, useState } from 'react';
import type { Session } from '../../protocol/types';
import { useDevices } from '../../stores/devices';
import {
  selectSessionLayout,
  useSessions,
  type DeviceGroup,
  type SessionKey,
  type SessionLayoutOptions,
} from '../../stores/sessions';
import { useSettings } from '../../stores/settings';

type SessionRecord = Record<SessionKey, Session>;

/** What narrows one list and not the other. The agent filter is both lists'. */
export type Narrowing = Pick<SessionLayoutOptions, 'deviceFilter' | 'statusFilter'>;

/**
 * A list's sessions, grouped by the one rule every session list follows. There
 * are none until the computers are known: a group has its computer's name and
 * says whether it is online, and would have an id for the one and Offline for
 * the other.
 */
export function useSessionGroups(
  query: string,
  { deviceFilter = null, statusFilter = 'all' }: Narrowing = {},
): DeviceGroup[] {
  const sessions = useSettledSessions();
  const agentFilter = useSessions((s) => s.agentFilter);
  const devices = useDevices((s) => (s.loaded ? s.devices : null));
  const collapsedDevices = useSettings((s) => s.collapsedDevices);
  const archiveExpanded = useSettings((s) => s.archiveExpanded);

  return useMemo(
    () =>
      devices === null
        ? []
        : selectSessionLayout(sessions, devices, {
            deviceFilter,
            agentFilter,
            statusFilter,
            query,
            collapsedDevices,
            archiveExpanded,
          }),
    [
      sessions,
      devices,
      deviceFilter,
      agentFilter,
      statusFilter,
      query,
      collapsedDevices,
      archiveExpanded,
    ],
  );
}

/**
 * Every session, as it was when anything but what it is doing last changed.
 * That alone changes every two seconds while a turn runs (A73) and moves no
 * row, so a list is not laid out again for it: a row reads its own session.
 */
export function useSettledSessions(): SessionRecord {
  const [settle] = useState(settledSessions);
  return useSessions((s) => settle(s.sessions));
}

/** Hands back the same sessions for as long as only what they are doing has changed. */
function settledSessions(): (sessions: SessionRecord) => SessionRecord {
  let settled: SessionRecord = {};
  return (sessions) => {
    if (!sameLayout(settled, sessions)) settled = sessions;
    return settled;
  };
}

function sameLayout(a: SessionRecord, b: SessionRecord): boolean {
  if (a === b) return true;
  const keys = Object.keys(b);
  return keys.length === Object.keys(a).length && keys.every((key) => sameButActivity(a[key], b[key]));
}

function sameButActivity(a: Session | undefined, b: Session | undefined): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  const fields = Object.keys({ ...a, ...b }) as (keyof Session)[];
  return fields.every((field) => field === 'activity' || a[field] === b[field]);
}
