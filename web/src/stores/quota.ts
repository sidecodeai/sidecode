/**
 * A33, A73: how much of each account is left, per device, for the rings beside
 * the session list and the panel they open.
 *
 * The windows come in a `device.agents` reply only. The device page asks for
 * one whenever it opens and leaves a copy here; everything else goes through
 * `refresh`, which asks only when the reading is older than its caller can use.
 * Nothing here runs on a timer, a device that is offline is not asked, and a
 * request that fails leaves the last reading with the time it was taken, so
 * whatever draws it can say how old it is. In memory only, gone at sign-out.
 */
import { create } from 'zustand';
import { rpc } from '../lib/gateway';
import type { AccountMethod, AgentAccount, AgentInfo, AgentLimit } from '../protocol/types';
import { useDevices } from './devices';

/** One window of an account. `left` runs from 1, untouched, down to 0, used up. */
export interface QuotaWindow {
  minutes: number;
  /** What the window is confined to when it is not everything, in the vendor's words. */
  scope?: string;
  left: number;
  /** When the window opens again, on the device's clock, if the vendor said. */
  resetsAt: number | null;
}

/**
 * One way an agent is signed in on the device. A key has no allowance of its
 * own, so its `windows` are empty; those of an account are when its vendor
 * reports none, or, with the device's own words in `error`, when the device
 * tried to read them and could not.
 */
export interface QuotaAccount {
  agent: string;
  provider: string;
  method: AccountMethod;
  plan: string | null;
  tier?: string;
  windows: QuotaWindow[];
  error?: string;
}

/** What a device last reported, and when that arrived by this browser's clock. */
export interface DeviceReading {
  at: number;
  accounts: QuotaAccount[];
}

interface QuotaState {
  readings: Record<string, DeviceReading>;
  /** The devices being asked right now. */
  pending: Record<string, true>;
  /**
   * Ask the device, if it is online and its reading is older than `maxAgeMs`,
   * five minutes unless the caller says. One request per device at a time: a
   * second caller waits for the first one's answer. It never rejects.
   */
  refresh: (deviceId: string, maxAgeMs?: number) => Promise<void>;
  /** A `device.agents` reply arrived for this device, whoever asked for it. */
  keep: (deviceId: string, agents: AgentInfo[], at?: number) => void;
  /** Sign-out: nothing of the previous account stays in the tab (`signOut`). */
  reset: () => void;
}

const MAX_AGE_MS = 5 * 60_000;

/** The request each device is answering. A reply that is no longer here is nobody's. */
const inFlight = new Map<string, Promise<void>>();

const toWindow = (limit: AgentLimit): QuotaWindow => ({
  minutes: limit.window_minutes,
  ...(limit.scope === undefined ? {} : { scope: limit.scope }),
  left: Math.min(1, Math.max(0, (100 - limit.used_percent) / 100)),
  resetsAt: limit.resets_at ?? null,
});

const toAccount = (agent: string, account: AgentAccount): QuotaAccount => ({
  agent,
  provider: account.provider,
  method: account.method,
  plan: account.plan ?? null,
  ...(account.tier === undefined ? {} : { tier: account.tier }),
  windows: (account.limits ?? []).map(toWindow),
  ...(account.limits_error === undefined ? {} : { error: account.limits_error }),
});

const isOnline = (deviceId: string): boolean =>
  useDevices.getState().devices.some((d) => d.device_id === deviceId && d.online);

const without = (pending: Record<string, true>, deviceId: string): Record<string, true> => {
  const next = { ...pending };
  delete next[deviceId];
  return next;
};

export const useQuota = create<QuotaState>((set, get) => ({
  readings: {},
  pending: {},

  refresh: (deviceId, maxAgeMs = MAX_AGE_MS) => {
    const asked = inFlight.get(deviceId);
    if (asked) return asked;
    const reading = get().readings[deviceId];
    if (reading && Date.now() - reading.at <= maxAgeMs) return Promise.resolve();
    if (!isOnline(deviceId)) return Promise.resolve();

    // Signing out drops the request from the map, so an answer that comes later
    // finds somebody else's place there, or nobody's, and writes nothing.
    const isCurrent = (): boolean => inFlight.get(deviceId) === request;
    const request: Promise<void> = rpc('device.agents', { device_id: deviceId })
      .then(({ agents }) => {
        if (isCurrent()) get().keep(deviceId, agents);
      })
      .catch(() => undefined)
      .finally(() => {
        if (!isCurrent()) return;
        inFlight.delete(deviceId);
        set((s) => ({ pending: without(s.pending, deviceId) }));
      });
    inFlight.set(deviceId, request);
    set((s) => ({ pending: { ...s.pending, [deviceId]: true } }));
    return request;
  },

  keep: (deviceId, agents, at = Date.now()) => {
    const accounts = agents.flatMap((agent) =>
      (agent.accounts ?? []).map((account) => toAccount(agent.agent, account)),
    );
    set((s) => ({ readings: { ...s.readings, [deviceId]: { at, accounts } } }));
  },

  reset: () => {
    inFlight.clear();
    set({ readings: {}, pending: {} });
  },
}));
