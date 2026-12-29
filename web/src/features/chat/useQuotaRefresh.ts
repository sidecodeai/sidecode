/**
 * When a device is asked what its accounts have left: the conversation page
 * comes to the front, opened or returned to, a turn ends on the device, and the
 * panel opens. Never on a timer, and never while nobody is looking or the
 * window is too narrow to draw the rings. A page that opens waits for the
 * gateway's socket, which comes after the list of devices. The store decides
 * whether a reading is old enough to ask again and leaves an offline device
 * alone.
 */
import { useCallback, useEffect, useState } from 'react';
import { useInFront } from '../../lib/useInFront';
import type { Session } from '../../protocol/types';
import { useConnection } from '../../stores/connection';
import { useDevices } from '../../stores/devices';
import { useQuota, type DeviceReading } from '../../stores/quota';
import { useSessions } from '../../stores/sessions';
import { useSidebarDrawn } from './useSidebarFold';

/** A request that brought nothing, and the reading it was meant to replace. */
interface Miss {
  deviceId: string;
  reading: DeviceReading | undefined;
}

export function useQuotaRefresh(deviceId: string | null): {
  /** Whether the last request came back empty-handed; the next answer clears it. */
  failed: boolean;
  /** Ask again if the reading is older than this, five minutes unless said. */
  ask: (maxAgeMs?: number) => void;
} {
  const [miss, setMiss] = useState<Miss | null>(null);
  const reading = useQuota((s) => (deviceId === null ? undefined : s.readings[deviceId]));

  const ask = useCallback(
    (maxAgeMs?: number) => {
      if (deviceId !== null) void missed(deviceId, maxAgeMs).then((found) => found && setMiss(found));
    },
    [deviceId],
  );

  const connected = useConnection((s) => s.status === 'open');
  const online = useDevices((s) => s.devices.some((d) => d.device_id === deviceId && d.online));
  const inFront = useInFront();
  const drawn = useSidebarDrawn();
  const watched = connected && online && inFront && drawn;

  useEffect(() => {
    if (!watched || deviceId === null) return;
    ask();
    return useSessions.subscribe((now, before) => {
      if (turnEnded(deviceId, now.sessions, before.sessions)) ask();
    });
  }, [watched, deviceId, ask]);

  return { failed: miss !== null && miss.deviceId === deviceId && miss.reading === reading, ask };
}

/** Ask, and say what was missed: null when an answer came or none was needed. */
async function missed(deviceId: string, maxAgeMs: number | undefined): Promise<Miss | null> {
  const reading = useQuota.getState().readings[deviceId];
  const answered = useQuota.getState().refresh(deviceId, maxAgeMs);
  const asked = useQuota.getState().pending[deviceId] === true;
  await answered;
  const unchanged = useQuota.getState().readings[deviceId] === reading;
  return asked && unchanged ? { deviceId, reading } : null;
}

type Sessions = Record<string, Session>;

const turnEnded = (deviceId: string, now: Sessions, before: Sessions): boolean =>
  Object.entries(now).some(
    ([key, session]) =>
      session.device_id === deviceId && session.turn === null && Boolean(before[key]?.turn),
  );
