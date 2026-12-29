/**
 * A33 — the words a device page puts on an account and its windows.
 * `docs/DESIGN.md` § "A device has a page": the vendor comes from a table of
 * four ids, and everything else the device reported is printed as it arrived.
 * What a window has left is said and drawn by the quota panel's own functions
 * (`quota-rings.test.ts`).
 */
import { afterEach, describe, expect, it } from 'vitest';
import { signInFacts, windowName, windowsOf } from '../src/features/devices/accounts';
import type { DeviceReading, QuotaWindow } from '../src/stores/quota';
import { useSettings } from '../src/stores/settings';
import { strings, vendorLabel } from '../src/strings';
import type { AgentAccount } from '../src/protocol/types';

afterEach(() => useSettings.setState({ language: 'en' }));

describe('the vendor a credential belongs to', () => {
  it('names the four ids the apps know', () => {
    expect(vendorLabel('anthropic')).toBe('Anthropic');
    expect(vendorLabel('openai')).toBe('OpenAI');
    expect(vendorLabel('xai')).toBe('xAI');
    // A64: Antigravity's account, with no plan, tier or email to follow it.
    expect(vendorLabel('google')).toBe('Google');
    expect(signInFacts({ provider: 'google', method: 'account' })).toEqual(['Google account']);
  });

  it('prints an id it does not know as itself', () => {
    expect(vendorLabel('mistral')).toBe('mistral');
  });
});

describe('the sign-in line', () => {
  it('reads vendor, plan, tier and email for an account', () => {
    const account: AgentAccount = {
      provider: 'anthropic',
      method: 'account',
      plan: 'max',
      tier: 'Max 5x',
      email: 'me@example.com',
    };
    expect(signInFacts(account)).toEqual(['Anthropic account', 'Max', 'Max 5x', 'me@example.com']);
  });

  it('raises the plan first letter and leaves the tier exactly as reported', () => {
    expect(
      signInFacts({ provider: 'openai', method: 'account', plan: 'pro', tier: 'gpt-5.4 priority' }),
    ).toEqual(['OpenAI account', 'Pro', 'gpt-5.4 priority']);
  });

  it('draws nothing for what the device did not report', () => {
    expect(signInFacts({ provider: 'xai', method: 'account', plan: null })).toEqual(['xAI account']);
  });

  it('leads a key with the vendor too, and names a third-party host when there is one', () => {
    expect(signInFacts({ provider: 'anthropic', method: 'api_key' })).toEqual(['Anthropic API key']);
    expect(signInFacts({ provider: 'openai', method: 'api_key', endpoint: 'api.relay.example' })).toEqual([
      'OpenAI API key',
      'api.relay.example',
    ]);
    expect(signInFacts({ provider: 'mistral', method: 'api_key' })).toEqual(['mistral API key']);
  });

  it('keeps the plan, the tier and the email untranslated in Chinese', () => {
    useSettings.setState({ language: 'zh-Hans' });
    expect(
      signInFacts({ provider: 'anthropic', method: 'account', plan: 'max', email: 'me@example.com' }),
    ).toEqual(['Anthropic 账户', 'Max', 'me@example.com']);
  });
});

describe('a window is named by its length', () => {
  it.each([
    [300, '5-hour'],
    [1440, '24-hour'],
    [10080, '7-day'],
    [60, '1-hour'],
    [20160, '14-day'],
    [90, '90-minute'],
  ])('reads %i minutes as %s', (minutes, expected) => {
    expect(windowName(minutes)).toBe(expected);
  });

  it('names the same window in Chinese', () => {
    useSettings.setState({ language: 'zh-Hans' });
    expect(windowName(300)).toBe('5 小时');
  });
});

describe('the windows of an account', () => {
  const account: AgentAccount = { provider: 'anthropic', method: 'account' };
  const window = (minutes: number): QuotaWindow => ({ minutes, left: 0.5, resetsAt: null });
  const kept = { plan: null, provider: 'anthropic' } as const;
  const reading: DeviceReading = {
    at: 0,
    accounts: [
      { ...kept, agent: 'claude', method: 'account', windows: [window(300)] },
      { ...kept, agent: 'pi', method: 'api_key', windows: [] },
      { ...kept, agent: 'pi', provider: 'openai', method: 'account', windows: [window(1440)] },
      { ...kept, agent: 'pi', method: 'account', windows: [window(10080)] },
    ],
  };

  it('are what the device last said of that agent, that vendor and that way to sign in', () => {
    expect(windowsOf(reading, 'claude', account)).toEqual([window(300)]);
    expect(windowsOf(reading, 'pi', account)).toEqual([window(10080)]);
    expect(windowsOf(reading, 'pi', { ...account, provider: 'openai' })).toEqual([window(1440)]);
  });

  it('are none for an account the device said nothing of, and before it has answered', () => {
    expect(windowsOf(reading, 'codex', account)).toEqual([]);
    expect(windowsOf(undefined, 'claude', account)).toEqual([]);
  });
});

describe('the line that stands where the meters go', () => {
  it('is the same two states in Chinese', () => {
    useSettings.setState({ language: 'zh-Hans' });
    expect(strings.devicePage.checking).toBe('检查中…');
    expect(strings.devicePage.offlineQuota).toBe('离线 · 无法获取额度');
  });
});
