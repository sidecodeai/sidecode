import type { QuotaWindow } from '../../stores/quota';
import { WindowLeft } from '../chat/WindowLeft';

/** A33 — what one window of an account has left, as the panel beside the session list says it. */
export function QuotaMeter({ window, now }: { window: QuotaWindow; now: number }) {
  return (
    <li className="device-page-meter">
      <WindowLeft window={window} now={now} />
    </li>
  );
}
