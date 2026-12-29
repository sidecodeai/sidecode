import { useEffect, useMemo } from 'react';
import { useSearchParams } from 'react-router';
import type { Device } from '../../../protocol/types';
import { useDevices } from '../../../stores/devices';
import { useStart } from '../../../stores/start';

export interface StartDevice {
  /** The computers a session can start on now. */
  online: Device[];
  /** The one it starts on; null while none has been online since the page opened. */
  device: Device | null;
}

/**
 * The computer a new session starts on: the one chosen, else the one the
 * address names (`?device=`), else the first that is online. Once settled it
 * stays, also when it goes offline, so the page never moves to another computer
 * by itself; and the address names it, so a reload opens the page the same way.
 */
export function useStartDevice(): StartDevice {
  const devices = useDevices((s) => s.devices);
  const chosen = useStart((s) => s.choices.deviceId);
  const [address, setAddress] = useSearchParams();
  const named = address.get('device');

  const online = useMemo(() => devices.filter((d) => d.online), [devices]);
  const device =
    devices.find((d) => d.device_id === chosen) ??
    online.find((d) => d.device_id === named) ??
    online[0] ??
    null;

  const id = device?.device_id ?? null;
  useEffect(() => {
    if (id !== null) useStart.getState().pickDevice(id);
  }, [id]);
  useEffect(() => {
    if (id !== null && id !== named) setAddress({ device: id }, { replace: true });
  }, [id, named, setAddress]);

  return { online, device };
}
