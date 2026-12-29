/**
 * What the quota rings beside the session list draw, and the words for it: a
 * ring per account with a window over all of its models, the session's agent
 * first, and what is left of each window now rather than when it was read.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { accountRings, orderAccounts, quotaLevel, windowNow } from '../src/features/chat/quotaRings';
import { accountNote, hasDetails, percentLeft, spokenRings, windowFacts } from '../src/features/chat/quotaText';
import type { QuotaAccount, QuotaWindow } from '../src/stores/quota';
import { useSettings } from '../src/stores/settings';

const NOW = new Date(2026, 11, 23, 14, 0).getTime();
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const FIVE_HOURS = 300;
const WEEK = 10_080;

const window = (minutes: number, left: number, over: Partial<QuotaWindow> = {}): QuotaWindow => ({
  minutes,
  left,
  resetsAt: NOW + 2 * HOUR,
  ...over,
});

const account = (agent: string, windows: QuotaWindow[], over: Partial<QuotaAccount> = {}): QuotaAccount => ({
  agent,
  provider: 'openai',
  method: 'account',
  plan: null,
  windows,
  ...over,
});

const claude = account('claude', [window(FIVE_HOURS, 0.84), window(WEEK, 0.46)], { provider: 'anthropic' });
const codex = account('codex', [window(FIVE_HOURS, 0.16)]);
const key = account('pi', [], { method: 'api_key' });

const drawn = (accounts: QuotaAccount[], agent: string | null = null) =>
  accountRings(accounts, agent, NOW).map((ring) => [
    ring.account.agent,
    ring.windows.map((w) => [w.minutes, w.left]),
  ]);

afterEach(() => useSettings.setState({ language: 'en' }));

describe('which rings are drawn', () => {
  it('is one for each account with a window, the shortest outside and the longest inside', () => {
    const backwards = account('claude', [window(WEEK, 0.46), window(FIVE_HOURS, 0.84)]);

    expect(drawn([backwards, codex])).toEqual([
      ['claude', [[FIVE_HOURS, 0.84], [WEEK, 0.46]]],
      ['codex', [[FIVE_HOURS, 0.16]]],
    ]);
  });

  it('puts the agent of the conversation first and keeps the rest as reported', () => {
    const grok = account('grok', [window(WEEK, 1)]);

    expect(drawn([claude, codex, grok], 'grok').map(([agent]) => agent)).toEqual(['grok', 'claude', 'codex']);
    expect(orderAccounts([claude, codex, grok], 'nobody')).toEqual([claude, codex, grok]);
  });

  it('is at most three', () => {
    const many = ['a', 'b', 'c', 'd'].map((agent) => account(agent, [window(WEEK, 0.5)]));

    expect(drawn(many, 'd').map(([agent]) => agent)).toEqual(['d', 'a', 'b']);
  });

  it('is none for a key, for an account that reports nothing and for a window of one model alone', () => {
    const fable = account('claude', [window(WEEK, 0.36, { scope: 'Fable' })]);

    expect(drawn([key, account('grok', []), fable])).toEqual([]);
  });

  it('is two arcs for an account with more windows: its shortest and its longest', () => {
    const three = account('codex', [window(1440, 0.5), window(WEEK, 0.9), window(FIVE_HOURS, 0.1)]);

    expect(drawn([three])).toEqual([['codex', [[FIVE_HOURS, 0.1], [WEEK, 0.9]]]]);
  });
});

describe('a window whose time to reset has passed since it was read', () => {
  it('is whole again, with nothing more to wait for', () => {
    const spent = window(FIVE_HOURS, 0.02, { resetsAt: NOW - MINUTE });

    expect(windowNow(spent, NOW)).toEqual({ minutes: FIVE_HOURS, left: 1, resetsAt: null });
    expect(drawn([account('codex', [spent])])).toEqual([['codex', [[FIVE_HOURS, 1]]]]);
    expect(windowFacts(windowNow(spent, NOW), NOW)).toEqual(['5-hour', '100% left']);
  });

  it('is as it was read until then, and for ever where the vendor named no time', () => {
    const ahead = window(FIVE_HOURS, 0.02);
    const open = window(FIVE_HOURS, 0.02, { resetsAt: null });

    expect(windowNow(ahead, NOW)).toBe(ahead);
    expect(windowNow(open, NOW)).toBe(open);
  });
});

describe('how little is left', () => {
  it('changes colour at a fifth and at a twentieth, as the ring does', () => {
    expect([21, 20, 6, 5, 0].map(quotaLevel)).toEqual(['plenty', 'low', 'low', 'last', 'last']);
  });
});

describe('a window in words', () => {
  it('says what is left, never what was used, and when it comes back', () => {
    expect(windowFacts(window(FIVE_HOURS, 0.744), NOW)).toEqual(['5-hour', '74% left', 'back in 2h']);
    expect(windowFacts(window(FIVE_HOURS, 0, { resetsAt: null }), NOW)).toEqual(['5-hour', '0% left']);
  });

  it('says what it is confined to right after its name', () => {
    expect(
      windowFacts(window(WEEK, 0.36, { scope: 'Fable', resetsAt: NOW + 72 * HOUR }), NOW),
    ).toEqual(['7-day', 'Fable', '36% left', 'back in 3d']);
  });

  it('counts down in the largest unit that still says something, and never to nothing', () => {
    const back = (ms: number) => windowFacts(window(FIVE_HOURS, 1, { resetsAt: NOW + ms }), NOW)[2];

    expect(back(20_000)).toBe('back in 1m');
    expect(back(59 * MINUTE)).toBe('back in 59m');
    expect(back(90 * MINUTE)).toBe('back in 2h');
    expect(back(47 * HOUR)).toBe('back in 47h');
    expect(back(50 * HOUR)).toBe('back in 2d');
  });

  it('is in Chinese when the interface is', () => {
    useSettings.setState({ language: 'zh-Hans' });

    expect(windowFacts(window(FIVE_HOURS, 0.74), NOW)).toEqual(['5 小时', '还剩 74%', '2 小时后恢复']);
  });

  it('rounds as the ring does', () => {
    expect(percentLeft(window(FIVE_HOURS, 0.504))).toBe(50);
    expect(percentLeft(window(FIVE_HOURS, 0.506))).toBe(51);
  });
});

describe('what stands beside an account', () => {
  it('is its plan, in the finest words there are, or that it is a key', () => {
    expect(accountNote({ ...claude, plan: 'max' }, [claude])).toBe('Max');
    expect(accountNote({ ...claude, plan: 'max', tier: 'Max (20x)' }, [claude])).toBe('Max (20x)');
    expect(accountNote(key, [key])).toBe('API key');
    expect(accountNote(claude, [claude])).toBe('');
  });

  it('names the vendor first where the agent is signed in more than one way', () => {
    const pi = account('pi', [window(WEEK, 0.5)], { provider: 'anthropic', plan: 'pro' });

    expect(accountNote(pi, [pi, key, claude])).toBe('Anthropic · Pro');
    expect(accountNote(key, [pi, key])).toBe('OpenAI · API key');
  });
});

describe('an account in the panel', () => {
  it('is worth a place for its plan, a window, being a key, or not being readable', () => {
    const bare = account('grok', []);

    expect(hasDetails(bare)).toBe(false);
    expect(hasDetails({ ...bare, plan: 'supergrok' })).toBe(true);
    expect(hasDetails({ ...bare, windows: [window(WEEK, 0.5, { scope: 'Fable' })] })).toBe(true);
    expect(hasDetails({ ...bare, error: 'Grok did not answer.' })).toBe(true);
    expect(hasDetails(key)).toBe(true);
  });
});

describe('the rings in words', () => {
  it('reads every number they draw', () => {
    expect(spokenRings(accountRings([claude, codex], 'codex', NOW))).toBe(
      "What's left, Codex 5-hour 16% left; Claude Code 5-hour 84% left, 7-day 46% left",
    );
  });
});
