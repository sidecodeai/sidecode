/**
 * Which of a device's accounts the rings beside the session list draw, and what
 * is left of each of their windows now rather than when it was read. Pure
 * functions of a reading (`stores/quota.ts`) and a clock.
 */
import type { QuotaAccount, QuotaWindow } from '../../stores/quota';

/** As many rings as fit beside the sidebar's other controls. */
const MAX_RINGS = 3;

/** How little a window has left, at the steps where its ring changes colour. */
export function quotaLevel(percent: number): 'plenty' | 'low' | 'last' {
  if (percent <= 5) return 'last';
  return percent <= 20 ? 'low' : 'plenty';
}

export interface AccountRing {
  account: QuotaAccount;
  /** The shortest window, which is drawn outside, then the longest where it is another. */
  windows: QuotaWindow[];
}

/** A window whose time to reset has passed since it was read is whole again, whatever was left. */
export function windowNow(window: QuotaWindow, now: number): QuotaWindow {
  const reopened = window.resetsAt !== null && window.resetsAt <= now;
  return reopened ? { ...window, left: 1, resetsAt: null } : window;
}

/** The session's agent first, the others in the order the device reported them. */
export function orderAccounts(accounts: QuotaAccount[], agent: string | null): QuotaAccount[] {
  const mine = (account: QuotaAccount): boolean => account.agent === agent;
  return [...accounts.filter(mine), ...accounts.filter((account) => !mine(account))];
}

/**
 * A ring per account that has a window over all of its models. One confined to
 * a model is a detail of the panel's, and an account without any window, a key
 * among them, has nothing to draw a ring of.
 */
export function accountRings(
  accounts: QuotaAccount[],
  agent: string | null,
  now: number,
): AccountRing[] {
  return orderAccounts(accounts, agent)
    .map((account) => ({ account, windows: ringWindows(account, now) }))
    .filter((ring) => ring.windows.length > 0)
    .slice(0, MAX_RINGS);
}

function ringWindows(account: QuotaAccount, now: number): QuotaWindow[] {
  const whole = account.windows
    .filter((window) => window.scope === undefined)
    .sort((a, b) => a.minutes - b.minutes);
  const ends = whole.length > 2 ? [...whole.slice(0, 1), ...whole.slice(-1)] : whole;
  return ends.map((window) => windowNow(window, now));
}
