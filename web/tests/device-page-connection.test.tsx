/**
 * A33 — the device page and the app's own connection. The list of devices comes over HTTP, so a page
 * opened by a reload or from a link shows an online device before the app is connected, and the app
 * itself refuses a request then, which says nothing of the device. The page waits for the connection
 * instead, and asks again when a lost one is back. All of this is the app's own code; only the
 * browser's socket is a stand-in.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { DevicePage } from '../src/features/devices/DevicePage';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useQuota } from '../src/stores/quota';
import { strings } from '../src/strings';
import type { SocketLike } from '../src/lib/ws';
import type { AgentInfo, Device } from '../src/protocol/types';
import { CLIENT_BUILD, devices } from '../mock/fixtures';

interface Frame {
  type: string;
  id: string;
}

/** The browser's end of a connection, which the test opens, answers on and loses. */
class FakeSocket implements SocketLike {
  static latest: FakeSocket;
  readonly sent: Frame[] = [];
  onopen: SocketLike['onopen'] = null;
  onclose: SocketLike['onclose'] = null;
  onerror: SocketLike['onerror'] = null;
  onmessage: SocketLike['onmessage'] = null;

  constructor() {
    FakeSocket.latest = this;
  }

  send(data: string): void {
    this.sent.push(JSON.parse(data) as Frame);
  }

  close(): void {
    /* the test says when a connection ends */
  }
}

const mac = devices.find(({ device_id: id }) => id === 'dev-mac')!;
const agent = mac.agents.find(({ agent: id }) => id === 'claude')!;

/** Claude with one account, and what is left of its five hours in the device's answer. */
const claude = (left?: number): AgentInfo => ({
  ...agent,
  accounts: [
    {
      provider: 'anthropic',
      method: 'account',
      ...(left === undefined ? {} : { limits: [{ window_minutes: 300, used_percent: 100 - left }] }),
    },
  ],
});

const device: Device = { ...mac, online: true, agents: [claude()] };

/** What the page asked over the connection there is now, of one kind. */
const asked = (kind = 'device.agents'): Frame[] =>
  FakeSocket.latest.sent.filter(({ type }) => type === kind);

const connect = () => act(async () => FakeSocket.latest.onopen?.({}));
const lose = () => act(async () => FakeSocket.latest.onclose?.({ code: 1006 }));
const dialAgain = () => act(async () => void vi.advanceTimersByTime(1_000));

/** The answer to the last question of a kind. */
const answer = (reply: { ok: true; result: unknown } | { ok: false; error: unknown }, kind?: string) =>
  act(async () => {
    const id = asked(kind).at(-1)?.id;
    FakeSocket.latest.onmessage?.({ data: JSON.stringify({ type: 'reply', id, ...reply }) });
  });
const answerWith = (left: number) => answer({ ok: true, result: { agents: [claude(left)] } });

const openPage = () =>
  act(async () => {
    render(
      <MemoryRouter initialEntries={['/devices/dev-mac']}>
        <Routes>
          <Route path="/devices/:deviceId" element={<DevicePage />} />
        </Routes>
      </MemoryRouter>,
    );
  });

const said = (): string => document.querySelector('.device-page-agent')?.textContent ?? '';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  vi.stubGlobal('WebSocket', FakeSocket);
  useDevices.setState({ devices: [device], loaded: true, error: null, updateErrors: {} });
  useQuota.getState().reset();
  useConnection.getState().connect(() => undefined);
});

afterEach(() => {
  useConnection.getState().disconnect();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('a page opened before the app is connected', () => {
  it('waits for the connection, and does not call an online device offline', async () => {
    await openPage();
    expect(screen.getByRole('img', { name: 'online' })).toBeInTheDocument();
    expect(said()).toContain(strings.devicePage.checking);
    expect(said()).not.toContain(strings.devicePage.offlineQuota);

    await connect();
    expect(asked()).toHaveLength(1);
    await answerWith(84);
    expect(said()).toContain('84% left');
  });
});

describe('a connection that is lost', () => {
  it('leaves the figures there, and is asked for new ones once it is back', async () => {
    await connect();
    await openPage();
    await answerWith(84);

    await lose();
    expect(said()).toContain('84% left');

    await dialAgain();
    await connect();
    expect(asked()).toHaveLength(1);
    expect(said()).toContain('84% left');
    await answerWith(61);
    expect(said()).toContain('61% left');
  });

  it('is not taken for a refusal when it goes before the answer comes', async () => {
    await connect();
    await openPage();
    expect(asked()).toHaveLength(1);

    await lose();
    expect(said()).toContain(strings.devicePage.checking);

    await dialAgain();
    await connect();
    await answerWith(84);
    expect(said()).toContain('84% left');
  });
});

/** A36: the gateway knows that the update failed, and the Retry adds why it could not be tried again. */
describe('a Retry of a failed update', () => {
  const line = () => document.querySelector('.device-page-update > span')?.textContent;
  const press = (name: string) =>
    act(async () => void fireEvent.click(screen.getByRole('button', { name })));
  async function retry(): Promise<void> {
    await press(strings.devices.retryUpdate);
    await press(strings.devices.updateConfirm);
  }
  async function comeBack(): Promise<void> {
    await dialAgain();
    await connect();
  }

  beforeEach(async () => {
    const client = { version: '1.4.6', build: CLIENT_BUILD, url: '/dist/rc_client-latest.whl' };
    const config = {
      public_origin: 'https://rc.example.com',
      stt: { enabled: false, languages: ['auto'] },
      push: { web_enabled: false, apns_enabled: false },
      version: '1.4.6',
      client,
    };
    useAuth.setState({ config });
    const failed: Device = { ...device, update_state: 'failed', update_message: 'it did not come back' };
    useDevices.setState({ devices: [failed] });
    await connect();
    await openPage();
  });

  it('says that there is no connection until there is one, and then what failed before', async () => {
    await lose();
    await retry();
    expect(line()).toBe(strings.devices.updateFailed(strings.errors.disconnected));

    await comeBack();
    expect(line()).toBe(strings.devices.updateFailed('it did not come back'));
    expect(screen.getByRole('button', { name: strings.devices.retryUpdate })).toBeEnabled();
  });

  it('goes on saying what the device answered', async () => {
    await retry();
    const busy = { code: 'conflict', message: '2 sessions running' };
    await answer({ ok: false, error: busy }, 'device.update');
    expect(line()).toBe(strings.devices.updateFailed('2 sessions running'));

    await lose();
    await comeBack();
    expect(line()).toBe(strings.devices.updateFailed('2 sessions running'));
  });
});

describe('a refusal from the gateway', () => {
  it('still says the device is offline', async () => {
    await connect();
    await openPage();
    await answer({ ok: false, error: { code: 'device_offline', message: 'the device is offline' } });
    expect(said()).toContain(strings.devicePage.offlineQuota);
  });
});
