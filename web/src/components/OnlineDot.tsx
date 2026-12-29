import { cx } from '../lib/cx';
import { strings } from '../strings';

/** A device's own dot: online, or not. */
export function OnlineDot({ online }: { online: boolean }) {
  return (
    <span
      className={cx('dot', online ? 'running' : 'offline')}
      role="img"
      aria-label={online ? strings.devices.online : strings.devices.offline}
    />
  );
}
