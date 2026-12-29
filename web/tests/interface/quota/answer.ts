/** What an account has left: what is kept of the device's answer, the rings, and the panel they open. */
import { createElement } from 'react';
import { QuotaRing } from '../../../src/components/QuotaRing';
import { accountRings, orderAccounts, type AccountRing } from '../../../src/features/chat/quotaRings';
import { hasDetails, percentLeft, spokenRings } from '../../../src/features/chat/quotaText';
import type { AgentInfo } from '../../../src/protocol/types';
import { useQuota, type DeviceReading, type QuotaAccount, type QuotaWindow } from '../../../src/stores/quota';
import { words } from '../bothLanguages';
import { atTime, onPage } from '../drawn';
import type { Question } from './accounts';
import { panelDrawn } from './panel';

const DEVICE = 'd';

export const whatIsLeftOf = ({ agents, agent, now }: Question): object =>
  atTime(now, () => {
    const reading = keep(agents, now);
    const { accounts } = reading;
    const rings = accountRings(accounts, agent ?? null, now);
    const inPanel = orderAccounts(accounts, agent ?? null).filter(hasDetails);
    return {
      accounts: accounts.map(asKept),
      rings: rings.map((ring) => ({ account: accounts.indexOf(ring.account), windows: arcsOf(ring) })),
      spoken: rings.length === 0 ? undefined : words(() => spokenRings(rings)),
      panel: panelDrawn(reading, agent ?? null, inPanel).map((section, i) => ({
        account: accounts.indexOf(inPanel[i] as QuotaAccount),
        ...section,
      })),
    };
  });

function keep(agents: readonly AgentInfo[], now: number): DeviceReading {
  useQuota.getState().keep(DEVICE, [...agents], now);
  const reading = useQuota.getState().readings[DEVICE] as DeviceReading;
  useQuota.getState().reset();
  return reading;
}

const asKept = ({ agent, provider, method, plan, tier, error, windows }: QuotaAccount): object => ({
  agent,
  provider,
  method,
  plan: plan ?? undefined,
  tier,
  error,
  windows: windows.map(windowKept),
});

const windowKept = ({ minutes, scope, left, resetsAt }: QuotaWindow): object => ({
  minutes,
  scope,
  left,
  resetsAt: resetsAt ?? undefined,
});

/** The arcs of a ring, each in the colour it is drawn in. */
function arcsOf({ account, windows }: AccountRing): object[] {
  const ring = createElement(QuotaRing, { agent: account.agent, arcs: windows });
  const { en: levels } = onPage(ring, (page) =>
    [...page.querySelectorAll('.quota-left')].map((arc) => arc.getAttribute('data-level')),
  );
  return windows.map((window, i) => ({
    minutes: window.minutes,
    left: window.left,
    percent: percentLeft(window),
    level: levels[i],
  }));
}
