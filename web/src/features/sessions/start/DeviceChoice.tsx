import { useEffect, useRef } from 'react';
import { cx } from '../../../lib/cx';
import { latency } from '../../../lib/format';
import type { Device } from '../../../protocol/types';
import { useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import { StartWord } from './StartWord';

/** The computer's name in the sentence, and the list of the others that are online. */
export function DeviceChoice({
  device,
  online,
  disabled,
}: {
  device: Device;
  online: Device[];
  disabled: boolean;
}) {
  return (
    <StartWord
      name={strings.start.chooseDevice}
      valueText={strings.newSession.deviceChoice(device.name, device.online)}
      word={<span className="start-word-text">{device.name}</span>}
      popup="listbox"
      disabled={disabled}
    >
      {(done) => <DeviceList chosen={device.device_id} devices={online} onDone={done} />}
    </StartWord>
  );
}

function DeviceList({
  chosen,
  devices,
  onDone,
}: {
  chosen: string;
  devices: Device[];
  onDone: () => void;
}) {
  const list = useRef<HTMLUListElement>(null);
  // The panel stands at the end of the page, where Tab would not find it.
  useEffect(() => {
    const row = list.current?.querySelector<HTMLElement>('[aria-selected="true"], [role="option"]');
    row?.focus({ preventScroll: true });
  }, []);

  return (
    <ul className="menu" role="listbox" aria-label={strings.start.chooseDevice} ref={list}>
      {devices.map((device) => (
        <li key={device.device_id} role="none">
          <button
            type="button"
            role="option"
            aria-selected={device.device_id === chosen}
            className={cx('menu-item', device.device_id === chosen && 'selected')}
            onClick={() => {
              useStart.getState().pickDevice(device.device_id);
              onDone();
            }}
          >
            <span className="menu-label">{device.name}</span>
            <span className="menu-desc">{latency(device.latency_ms)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
