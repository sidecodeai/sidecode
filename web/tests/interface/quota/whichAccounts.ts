/** Which accounts have a ring, which are in the panel, and what each is called there. */
import type { AgentInfo } from '../../../src/protocol/types';
import { account, at2pm, DAY, FIVE_HOURS, HOUR, key, signedIn, used, WEEK } from './accounts';

const claude = signedIn(
  'claude',
  account('anthropic', { plan: 'max', tier: 'Max 20x', limits: [used(FIVE_HOURS, 16, 2 * HOUR), used(WEEK, 54, 3 * DAY)] }),
);
const codex = signedIn('codex', account('openai', { plan: 'pro', limits: [used(FIVE_HOURS, 84, HOUR)] }));
const grok = signedIn('grok', account('xai', { plan: 'supergrok', limits: [used(WEEK, 30, 5 * DAY)] }));
const antigravity = signedIn(
  'antigravity',
  account('google', { tier: 'Google AI Pro', limits: [used(FIVE_HOURS, 0, undefined, { scope: 'Gemini Models' }), used(WEEK, 8, 6 * DAY)] }),
);

const anthropicForPi = account('anthropic', { plan: 'pro', limits: [used(FIVE_HOURS, 50, HOUR)] });

export const whichAccounts = [
  at2pm('an account with two windows', [claude]),
  at2pm('the shorter window is drawn outside, whatever order they come in', [
    signedIn('claude', account('anthropic', { plan: 'max', limits: [used(WEEK, 54, 3 * DAY), used(FIVE_HOURS, 16, 2 * HOUR)] })),
  ]),
  at2pm("the conversation's agent comes first, the others as the device has them", [claude, codex, grok], 'grok'),
  at2pm('a conversation with an agent that has no account', [claude, codex], 'pi'),
  at2pm('four accounts: three rings, and all of them in the panel', [claude, codex, grok, antigravity], 'antigravity'),
  at2pm('three windows: an arc for the shortest and the longest, a line for each', [
    signedIn(
      'codex',
      account('openai', { plan: 'pro', limits: [used(1440, 50, 9 * HOUR), used(WEEK, 10, 6 * DAY), used(FIVE_HOURS, 90, HOUR)] }),
    ),
  ]),
  at2pm('a window of one model has a line that names it, and no arc', [
    signedIn(
      'claude',
      account('anthropic', { tier: 'Max 20x', limits: [used(FIVE_HOURS, 16, HOUR), used(WEEK, 64, 3 * DAY, { scope: 'Fable' })] }),
    ),
  ]),
  at2pm('an account with a window of one model alone has no ring', [
    signedIn('claude', account('anthropic', { plan: 'max', limits: [used(WEEK, 64, 3 * DAY, { scope: 'Fable' })] })),
  ]),
  at2pm('a key has no ring', [signedIn('pi', key('openai', { endpoint: 'api.relay.example' }))]),
  at2pm('without a window an account is in the panel for its plan, and not at all without one', [
    signedIn('codex', account('openai', { plan: 'plus', limits: [] })),
    signedIn('grok', account('xai', { plan: null })),
  ]),
  at2pm('an account the device could not read', [
    signedIn('codex', account('openai', { plan: 'pro', limits_error: 'Codex did not answer.' })),
    signedIn('grok', account('xai', { limits_error: 'Grok did not answer.' })),
  ]),
  at2pm('no agent has an account', [{ agent: 'claude' } as AgentInfo, signedIn('codex')]),
  at2pm('the vendor tells two accounts of one agent apart', [signedIn('pi', anthropicForPi, key('openai')), codex]),
  at2pm('it has nothing to tell apart when the other account has nothing to say', [
    signedIn('pi', anthropicForPi, account('openai')),
  ]),
  at2pm('an agent and a vendor nobody here has heard of', [
    signedIn('cursor', account('acme', { plan: 'team', limits: [used(FIVE_HOURS, 25, HOUR)] }), key('acme')),
  ]),
];
