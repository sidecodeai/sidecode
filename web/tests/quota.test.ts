/**
 * A33, A73 — how much of each account is left, for the rings beside the session
 * list: what a `device.agents` reply turns into, and when the device is asked
 * for one. Only when the reading is older than the caller can use, one request
 * per device at a time, never an offline device; a failure leaves the last
 * reading with its own time, and signing out leaves nothing, a reply still on
 * its way included.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RequestError } from '../src/lib/ws';
import { useDevices } from '../src/stores/devices';
import { useQuota } from '../src/stores/quota';
import { signOut } from '../src/stores/signOut';
import type { AgentAccount, AgentInfo } from '../src/protocol/types';
import { claudeAgent, codexAgent, devices } from '../mock/fixtures';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const NOW = 1_798_000_000_000;
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

const withAccounts = (agent: AgentInfo, accounts: AgentAccount[]): AgentInfo => ({ ...agent, accounts });

const claude = withAccounts(claudeAgent, [
  {
    provider: 'anthropic',
    method: 'account',
    plan: 'max',
    tier: 'max_5x',
    limits: [
      { window_minutes: 300, used_percent: 26, resets_at: NOW + 2 * HOUR },
      { window_minutes: 10_080, used_percent: 59, resets_at: NOW + 72 * HOUR },
      { window_minutes: 10_080, scope: 'Fable', used_percent: 97 },
    ],
  },
]);

const codex = withAccounts(codexAgent, [
  { provider: 'openai', method: 'account', plan: 'pro', limits_error: 'Codex did not answer.' },
  { provider: 'relay', method: 'api_key', endpoint: 'api.relay.example' },
]);

/** The next request, answered or refused when the test says so. */
function heldRequest() {
  let resolve: (value: { agents: AgentInfo[] }) => void = () => undefined;
  let reject: (reason: Error) => void = () => undefined;
  rpcMock.mockImplementationOnce(
    () =>
      new Promise((ok, fail) => {
        resolve = ok;
        reject = fail;
      }),
  );
  return {
    answer: (agents: AgentInfo[]) => resolve({ agents }),
    refuse: () => reject(new RequestError({ code: 'device_offline', message: 'gone' })),
  };
}

const passTime = (ms: number): void => {
  vi.setSystemTime(Date.now() + ms);
};

const reading = (deviceId = 'dev-mac') => useQuota.getState().readings[deviceId];

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  rpcMock.mockReset();
  rpcMock.mockResolvedValue({ agents: [claude] });
  useQuota.getState().reset();
  useDevices.setState({ devices: devices.map((d) => ({ ...d, online: true })), loaded: true });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('a reading', () => {
  it('says how much of every window is left, and when it opens again', () => {
    useQuota.getState().keep('dev-mac', [claude], NOW);

    expect(reading()).toEqual({
      at: NOW,
      accounts: [
        {
          agent: 'claude',
          provider: 'anthropic',
          method: 'account',
          plan: 'max',
          tier: 'max_5x',
          windows: [
            { minutes: 300, left: 0.74, resetsAt: NOW + 2 * HOUR },
            { minutes: 10_080, left: 0.41, resetsAt: NOW + 72 * HOUR },
            { minutes: 10_080, scope: 'Fable', left: 0.03, resetsAt: null },
          ],
        },
      ],
    });
  });

  it('keeps an account the device could not read, with the device’s words, and a key with nothing', () => {
    useQuota.getState().keep('dev-mac', [codex]);

    expect(reading()?.accounts).toEqual([
      {
        agent: 'codex',
        provider: 'openai',
        method: 'account',
        plan: 'pro',
        windows: [],
        error: 'Codex did not answer.',
      },
      { agent: 'codex', provider: 'relay', method: 'api_key', plan: null, windows: [] },
    ]);
  });

  it('never leaves the range of a ring, whatever the vendor counted', () => {
    const limits = [120, -4].map((used_percent) => ({ window_minutes: 300, used_percent }));
    useQuota.getState().keep('dev-mac', [
      withAccounts(claudeAgent, [{ provider: 'anthropic', method: 'account', limits }]),
    ]);

    expect(reading()?.accounts[0]?.windows.map((w) => w.left)).toEqual([0, 1]);
    expect(reading()?.accounts[0]?.plan).toBeNull();
  });
});

describe('asking the device', () => {
  it('asks when nothing was read yet, and says so while it waits', async () => {
    const request = heldRequest();
    const asked = useQuota.getState().refresh('dev-mac');

    expect(rpcMock).toHaveBeenCalledWith('device.agents', { device_id: 'dev-mac' });
    expect(useQuota.getState().pending).toEqual({ 'dev-mac': true });
    expect(reading()).toBeUndefined();

    passTime(MINUTE);
    request.answer([claude]);
    await asked;

    expect(useQuota.getState().pending).toEqual({});
    expect(reading()?.at).toBe(NOW + MINUTE);
  });

  it('leaves a reading alone for five minutes, or as long as the caller says', async () => {
    await useQuota.getState().refresh('dev-mac');
    passTime(5 * MINUTE);
    await useQuota.getState().refresh('dev-mac');
    expect(rpcMock).toHaveBeenCalledTimes(1);

    await useQuota.getState().refresh('dev-mac', MINUTE);
    expect(rpcMock).toHaveBeenCalledTimes(2);

    passTime(5 * MINUTE + 1);
    await useQuota.getState().refresh('dev-mac');
    expect(rpcMock).toHaveBeenCalledTimes(3);
  });

  it('counts a reading the device page took', async () => {
    useQuota.getState().keep('dev-mac', [claude]);
    await useQuota.getState().refresh('dev-mac');

    expect(rpcMock).not.toHaveBeenCalled();
  });

  it('asks one device once at a time, and each device for itself', async () => {
    const mac = heldRequest();
    const ci = heldRequest();
    const both = [useQuota.getState().refresh('dev-mac'), useQuota.getState().refresh('dev-mac', 0)];
    const other = useQuota.getState().refresh('dev-ci');
    expect(rpcMock).toHaveBeenCalledTimes(2);

    mac.answer([claude]);
    await Promise.all(both);
    expect(useQuota.getState().pending).toEqual({ 'dev-ci': true });

    ci.answer([codex]);
    await other;
    expect(Object.keys(useQuota.getState().readings).sort()).toEqual(['dev-ci', 'dev-mac']);
  });

  it('does not ask a device that is offline or unknown, and keeps what it said last', async () => {
    useQuota.getState().keep('dev-mac', [claude], NOW - HOUR);
    useDevices.setState({ devices: devices.map((d) => ({ ...d, online: false })) });

    await useQuota.getState().refresh('dev-mac');
    await useQuota.getState().refresh('dev-elsewhere');

    expect(rpcMock).not.toHaveBeenCalled();
    expect(reading()?.at).toBe(NOW - HOUR);
  });

  it('keeps the last reading and its time when the device fails, and asks again next time', async () => {
    useQuota.getState().keep('dev-mac', [claude], NOW - HOUR);
    const request = heldRequest();
    const asked = useQuota.getState().refresh('dev-mac');
    request.refuse();
    await asked;

    expect(reading()?.at).toBe(NOW - HOUR);
    expect(reading()?.accounts).toHaveLength(1);
    expect(useQuota.getState().pending).toEqual({});

    await useQuota.getState().refresh('dev-mac');
    expect(rpcMock).toHaveBeenCalledTimes(2);
    expect(reading()?.at).toBe(NOW);
  });
});

describe('signing out', () => {
  it('leaves nothing, and a reply that comes after it writes nothing', async () => {
    useQuota.getState().keep('dev-ci', [codex]);
    const request = heldRequest();
    const asked = useQuota.getState().refresh('dev-mac');

    signOut();
    expect(useQuota.getState().readings).toEqual({});
    expect(useQuota.getState().pending).toEqual({});

    request.answer([claude]);
    await asked;
    expect(useQuota.getState().readings).toEqual({});
  });

  it('does not let the last account’s reply end the next one’s request', async () => {
    const before = heldRequest();
    const asked = useQuota.getState().refresh('dev-mac');
    useQuota.getState().reset();

    const after = heldRequest();
    const next = useQuota.getState().refresh('dev-mac');
    before.answer([codex]);
    await asked;
    expect(useQuota.getState().pending).toEqual({ 'dev-mac': true });
    expect(reading()).toBeUndefined();

    after.answer([claude]);
    await next;
    expect(reading()?.accounts[0]?.agent).toBe('claude');
  });
});
