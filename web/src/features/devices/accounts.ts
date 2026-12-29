/**
 * A33 — the words a device page puts on an account and its quota windows.
 *
 * Everything here is a pure function of what the device reported. The vendor's
 * name comes from the small table in `strings.ts`; the plan word, the tier, the
 * email and the third-party host are printed exactly as they arrived, in both
 * interface languages, because they are data rather than the app's own words.
 * `docs/DESIGN.md` § "A device has a page" and § "Quota is a meter".
 */
import type { AgentAccount } from '../../protocol/types';
import type { DeviceReading, QuotaWindow } from '../../stores/quota';
import { strings, vendorLabel } from '../../strings';

/** The plan reads as a word rather than as an id: `max` is drawn "Max". */
function planWord(plan: string): string {
  return plan.charAt(0).toUpperCase() + plan.slice(1);
}

/**
 * The one line under an agent's name, fact by fact. Both methods lead with the
 * vendor: "Anthropic account", "Max", "Max 5x", "me@example.com"; "Anthropic API
 * key" alone, or "OpenAI API key", "api.relay.example". Nothing is drawn for
 * what the device did not report.
 */
export function signInFacts(account: AgentAccount): string[] {
  const vendor = vendorLabel(account.provider);
  if (account.method === 'api_key') {
    const key = strings.devicePage.apiKeyOf(vendor);
    return account.endpoint ? [key, account.endpoint] : [key];
  }
  const facts = [strings.devicePage.accountOf(vendor)];
  if (account.plan) facts.push(planWord(account.plan));
  if (account.tier) facts.push(account.tier);
  if (account.email) facts.push(account.email);
  return facts;
}

/**
 * A window is named by its length in the reader's units: 300 minutes is
 * "5-hour", 1440 is "24-hour", 10080 is "7-day". A day is only reached above a
 * day's worth of hours, so a window of exactly 24 hours stays an hour window.
 */
export function windowName(minutes: number): string {
  if (minutes % 60 !== 0) return strings.devicePage.windowMinutes(minutes);
  const hours = minutes / 60;
  if (hours > 24 && minutes % 1440 === 0) return strings.devicePage.windowDays(minutes / 1440);
  return strings.devicePage.windowHours(hours);
}

/** An account's windows in what the device last said, where the vendor and the kind of sign-in tell an agent's accounts apart. */
export function windowsOf(
  reading: DeviceReading | undefined,
  agent: string,
  account: AgentAccount,
): QuotaWindow[] {
  const kept = reading?.accounts.find(
    (one) =>
      one.agent === agent && one.provider === account.provider && one.method === account.method,
  );
  return kept?.windows ?? [];
}
