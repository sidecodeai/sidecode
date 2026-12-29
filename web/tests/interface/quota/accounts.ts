/** What a device says of its agents' accounts, and when it is asked. */
import type { AgentAccount, AgentInfo, AgentLimit } from '../../../src/protocol/types';

/** 23 December 2026, 14:00. */
export const NOW = Date.UTC(2026, 11, 23, 14);
export const MINUTE = 60_000;
export const HOUR = 60 * MINUTE;
export const DAY = 24 * HOUR;

export const FIVE_HOURS = 300;
export const WEEK = 10_080;

/** What is known of an account besides its vendor, in the order the protocol names it. */
type Known = Omit<Partial<AgentAccount>, 'provider' | 'method'>;

export const signedIn = (agent: string, ...accounts: AgentAccount[]): AgentInfo => ({ agent, accounts }) as AgentInfo;

export const account = (provider: string, known: Known = {}): AgentAccount => ({ provider, method: 'account', ...known });

export const key = (provider: string, known: Known = {}): AgentAccount => ({ provider, method: 'api_key', ...known });

/** A window, how many percent of it are used, and in how long it opens again. */
export const used = (minutes: number, percent: number, backIn?: number, more: Partial<AgentLimit> = {}): AgentLimit => ({
  window_minutes: minutes,
  ...more,
  used_percent: percent,
  ...(backIn === undefined ? {} : { resets_at: NOW + backIn }),
});

export interface Question {
  readonly name: string;
  readonly agents: readonly AgentInfo[];
  /** The agent of the conversation beside the list. */
  readonly agent?: string;
  readonly now: number;
}

/** What a device says, asked at 14:00 beside no conversation, or beside one with that agent. */
export const at2pm = (name: string, agents: readonly AgentInfo[], agent?: string): Question => ({
  name,
  agents,
  ...(agent === undefined ? {} : { agent }),
  now: NOW,
});
