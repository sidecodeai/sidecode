/** What is left of a window, in which colour, and when it comes back. */
import type { AgentLimit } from '../../../src/protocol/types';
import { account, at2pm, DAY, FIVE_HOURS, HOUR, MINUTE, NOW, signedIn, used, WEEK, type Question } from './accounts';

const ofClaude = (name: string, limits: AgentLimit[]): Question =>
  at2pm(name, [signedIn('claude', account('anthropic', { limits }))]);

/** Lengths that are not each other's, for as many windows as a question needs. */
const [HOURLY, DAILY, MONTHLY] = [60, 1440, 43_200];

export const whatIsLeft = [
  ofClaude('a window is whole again from the moment it resets', [
    used(FIVE_HOURS, 98, -MINUTE),
    used(DAILY, 100, 0),
    used(WEEK, 99, 1000),
  ]),
  ofClaude('a window without a time to reset stays as it was read', [
    used(FIVE_HOURS, 98),
    { ...used(WEEK, 40), resets_at: null },
  ]),
  ofClaude('the colour changes at a fifth and at a twentieth', [
    used(HOURLY, 79, HOUR),
    used(FIVE_HOURS, 80, HOUR),
    used(DAILY, 94, HOUR),
    used(WEEK, 95, HOUR),
    used(MONTHLY, 100, HOUR),
  ]),
  ofClaude('the colour goes by the number that is said', [
    used(HOURLY, 79.4, HOUR),
    used(FIVE_HOURS, 79.6, HOUR),
    used(DAILY, 94.4, HOUR),
    used(WEEK, 94.6, HOUR),
  ]),
  ofClaude('a vendor that counts past both ends', [used(FIVE_HOURS, 120, HOUR), used(WEEK, -4, DAY)]),
  ofClaude('it comes back in the largest unit that still says something, and never in nothing', [
    used(HOURLY, 50, MINUTE / 3),
    used(FIVE_HOURS, 50, 59 * MINUTE),
    used(DAILY, 50, 90 * MINUTE),
    used(WEEK, 50, 47 * HOUR),
    used(MONTHLY, 50, 50 * HOUR),
  ]),
  ofClaude('minutes are rounded up, hours and days to the nearest', [
    used(HOURLY, 50, 59 * MINUTE + 1000),
    used(FIVE_HOURS, 50, 89 * MINUTE),
    used(DAILY, 50, 47 * HOUR + 29 * MINUTE),
    used(WEEK, 50, 47 * HOUR + 30 * MINUTE),
    used(MONTHLY, 50, 60 * HOUR),
  ]),
  ofClaude('a window is called by its length', [
    used(30, 50),
    used(HOURLY, 50),
    used(90, 50),
    used(DAILY, 50),
    used(2 * DAILY, 50),
    used(2 * DAILY + HOURLY, 50),
  ]),
  { ...ofClaude('the same reading an hour later', [used(FIVE_HOURS, 98, 30 * MINUTE), used(WEEK, 40, DAY)]), now: NOW + HOUR },
];
