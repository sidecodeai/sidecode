import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { QuotaRing } from '../../components/QuotaRing';
import { useTooltip } from '../../components/useTooltip';
import { cx } from '../../lib/cx';
import { useNow } from '../../lib/useNow';
import { useDevices } from '../../stores/devices';
import { useQuota } from '../../stores/quota';
import { strings } from '../../strings';
import { QuotaPanel } from './QuotaPanel';
import { accountRings } from './quotaRings';
import { spokenRings } from './quotaText';
import { useQuotaRefresh } from './useQuotaRefresh';
import './quota.css';

interface Props {
  /** The computer the rings are about. */
  deviceId: string | null;
  /** The agent of the conversation beside the list, whose accounts come first. */
  agent: string | null;
  /** On the rail: one ring under another. */
  upright: boolean;
}

/** Opening the panel is asking, so it takes a fresher reading than the rings do. */
const PANEL_MAX_AGE_MS = 60_000;

/**
 * What the accounts on the conversation's computer have left, as a ring each,
 * and the panel that says it in words. It is drawn once there is something to
 * draw, on the side of its neighbours where its coming moves none of them.
 */
export function QuotaCapsule({ deviceId, agent, upright }: Props) {
  const reading = useQuota((s) => (deviceId === null ? undefined : s.readings[deviceId]));
  const online = useDevices((s) => s.devices.some((d) => d.device_id === deviceId && d.online));
  const { failed, ask } = useQuotaRefresh(deviceId);
  const now = useNow(60_000);
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  const { triggerProps, tooltip } = useTooltip(strings.quota.open, upright ? 'right' : 'bottom');

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) button.current?.focus({ preventScroll: true });
  }, []);

  // The panel is about one computer: moving on to another's conversation closes it.
  useEffect(() => () => setOpen(false), [deviceId]);

  const rings = accountRings(reading?.accounts ?? [], agent, now);
  if (!reading || rings.length === 0) return null;

  const toggle = (): void => {
    if (!open) ask(PANEL_MAX_AGE_MS);
    setOpen(!open);
  };

  return (
    <>
      <button
        {...triggerProps}
        ref={button}
        type="button"
        className={cx('quota-capsule glass', upright && 'upright')}
        aria-label={spokenRings(rings)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={toggle}
      >
        {rings.map(({ account, windows }) => (
          <QuotaRing
            key={`${account.agent}/${account.provider}`}
            agent={account.agent}
            arcs={windows}
            dimmed={!online || failed}
          />
        ))}
      </button>
      {tooltip}
      {open && deviceId !== null ? (
        <QuotaPanel
          id={panelId}
          anchor={button}
          align={upright ? 'start' : 'end'}
          deviceId={deviceId}
          reading={reading}
          agent={agent}
          online={online}
          failed={failed}
          onClose={close}
        />
      ) : null}
    </>
  );
}
