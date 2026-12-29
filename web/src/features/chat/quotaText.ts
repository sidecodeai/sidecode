/**
 * The words of the quota rings and of the panel they open: what is left, never
 * what was used, and when it comes back.
 */
import type { QuotaAccount, QuotaWindow } from '../../stores/quota';
import { agentLabel, strings, vendorLabel } from '../../strings';
import { windowName } from '../devices/accounts';
import type { AccountRing } from './quotaRings';

const MINUTE = 60_000;

/** Whole percents, rounded as the ring rounds them, so the two never disagree. */
export const percentLeft = (window: QuotaWindow): number => Math.round(window.left * 100);

/** How far off a moment is, in the largest unit that still says something. */
function until(ms: number): string {
  const minutes = Math.max(1, Math.ceil(ms / MINUTE));
  if (minutes < 60) return strings.format.minutes(minutes);
  const hours = Math.round(minutes / 60);
  if (hours < 48) return strings.format.hours(hours);
  return strings.format.days(Math.round(hours / 24));
}

/** What is said of a window, fact by fact: "7-day", "Fable" where it is confined to that, "36% left", "back in 3d". */
export function windowFacts(window: QuotaWindow, now: number): string[] {
  const facts = [windowName(window.minutes)];
  if (window.scope) facts.push(window.scope);
  facts.push(strings.quota.left(percentLeft(window)));
  if (window.resetsAt !== null) facts.push(strings.quota.resets(until(window.resetsAt - now)));
  return facts;
}

/** Whether there is more to say of an account than its name: a plan, a window, or that it could not be read. */
export function hasDetails(account: QuotaAccount): boolean {
  return account.windows.length > 0 || account.error !== undefined || planOf(account) !== '';
}

/**
 * What stands behind an account's name: its plan in the finest words there are,
 * or that it is a key, which has no plan. Where the agent is signed in more than
 * one way the vendor comes first, since the agent's name no longer tells them
 * apart.
 */
export function accountNote(account: QuotaAccount, accounts: QuotaAccount[]): string {
  const several = accounts.filter((other) => other.agent === account.agent).length > 1;
  return [several ? vendorLabel(account.provider) : '', planOf(account)].filter(Boolean).join(' · ');
}

function planOf(account: QuotaAccount): string {
  if (account.method === 'api_key') return strings.quota.apiKey;
  if (account.tier) return account.tier;
  const plan = account.plan ?? '';
  return plan.charAt(0).toUpperCase() + plan.slice(1);
}

/** The rings in words, for whoever cannot see them. */
export function spokenRings(rings: AccountRing[]): string {
  const accounts = rings.map(({ account, windows }) => {
    const left = windows.map(
      (window) => `${windowName(window.minutes)} ${strings.quota.left(percentLeft(window))}`,
    );
    return `${agentLabel(account.agent)} ${left.join(', ')}`;
  });
  return strings.a11y.choice(strings.quota.open, accounts.join('; '));
}
