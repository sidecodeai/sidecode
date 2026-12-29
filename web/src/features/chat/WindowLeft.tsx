import type { QuotaWindow } from '../../stores/quota';
import { quotaLevel, windowNow } from './quotaRings';
import { percentLeft, windowFacts } from './quotaText';
import './quota.css';

/**
 * What a window has left: the sentence, and a bar as long as what it says. The
 * panel beside the session list and the device's page (A33) both draw it, so the
 * two always agree.
 */
export function WindowLeft({ window: read, now }: { window: QuotaWindow; now: number }) {
  const window = windowNow(read, now);
  const percent = percentLeft(window);
  return (
    <>
      <p className="facts">
        {windowFacts(window, now).map((fact) => (
          <span key={fact}>{fact}</span>
        ))}
      </p>
      <span className="quota-bar" data-level={quotaLevel(percent)} aria-hidden>
        <i style={{ width: `${percent}%` }} />
      </span>
    </>
  );
}
