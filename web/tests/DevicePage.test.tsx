/**
 * A33 — a device has a page. `docs/DESIGN.md` § "A device has a page" and
 * § "Quota is a meter, drawn for accounts only": one card per agent the device
 * found, how each is signed in, what is left of each window for accounts only,
 * fresh figures asked for the moment the page opens, and nothing drawn for what
 * the device did not report.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { DevicePage } from '../src/features/devices/DevicePage';
import { api } from '../src/lib/api';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useQuota } from '../src/stores/quota';
import { strings } from '../src/strings';
import { rpc } from '../src/lib/gateway';
import { RequestError } from '../src/lib/ws';
import { deviceAgents, devices, grokAgent, withoutLimits } from '../mock/fixtures';
import type { AgentInfo, Device } from '../src/protocol/types';

vi.mock('../src/lib/gateway', () => ({ rpc: vi.fn() }));

const deviceNamed = (id: string): Device => {
  const found = devices.find((d) => d.device_id === id);
  if (!found) throw new Error(`no mock device ${id}`);
  return found;
};

const freshAgents = (id: string): AgentInfo[] => {
  const found = deviceAgents[id];
  if (!found) throw new Error(`no mock agents for ${id}`);
  return found;
};

/** The reply the device sends back: the same agents, with their windows. */
const answersWithLimits = (id: string) =>
  vi.mocked(rpc).mockResolvedValue({ agents: freshAgents(id) } as never);

const renderPage = (id: string) =>
  render(
    <MemoryRouter initialEntries={[`/devices/${id}`]}>
      <Routes>
        <Route path="/devices/:deviceId" element={<DevicePage />} />
      </Routes>
    </MemoryRouter>,
  );

const cardOf = (name: string): HTMLElement => {
  const heading = screen.getByText(name);
  const card = heading.closest('.device-page-agent');
  if (!card) throw new Error(`no card for ${name}`);
  return card as HTMLElement;
};

/** The lines of facts a selector finds, each put together with the dot the stylesheet draws. */
const factsOf = (parent: ParentNode, selector: string): string[] =>
  [...parent.querySelectorAll(selector)].map((line) =>
    [...line.children].map((fact) => fact.textContent).join(' · '),
  );

/** What a card says of its windows, a line over each bar. */
const metersOf = (card: ParentNode): string[] => factsOf(card, '.device-page-meter > .facts');

/** How a card says each of its accounts is signed in. */
const signInsOf = (card: ParentNode): string[] => factsOf(card, '.device-page-signin.facts');

/** How each bar of a card is drawn: in which colour, and how long. */
const barsOf = (card: ParentNode): (string | undefined)[][] =>
  [...card.querySelectorAll<HTMLElement>('.quota-bar')].map((bar) => [
    bar.dataset.level,
    bar.querySelector('i')?.style.width,
  ]);

beforeEach(() => {
  useConnection.setState({ status: 'open' });
  useDevices.setState({ devices: [...devices], loaded: true, error: null, updateErrors: {} });
  useQuota.getState().reset();
  vi.mocked(rpc).mockReset();
  answersWithLimits('dev-mac');
});

afterEach(() => {
  vi.mocked(rpc).mockReset();
  vi.restoreAllMocks();
});

describe('a device that is not in the list', () => {
  it('is said to be gone once the list has come, and not because the request for it failed', async () => {
    useDevices.setState({ devices: [], loaded: false });
    vi.spyOn(api, 'devices').mockRejectedValue(new Error('bad gateway'));
    renderPage('dev-gone');
    await waitFor(() => expect(useDevices.getState().error).toBe('bad gateway'));
    expect(screen.queryByText(strings.devicePage.gone)).toBeNull();
    expect(document.querySelector('.loading')).not.toBeNull();

    act(() => useDevices.getState().replaceAll(devices));
    expect(screen.getByText(strings.devicePage.gone)).toBeInTheDocument();
    expect(document.querySelector('.loading')).toBeNull();
  });
});

describe('the header and the agent list', () => {
  // `docs/DESIGN.md` § "The device row": the row dropped both of these, and
  // this line under the title is the only place left that carries them.
  it('keeps the hostname and the architecture the row no longer shows', async () => {
    renderPage('dev-mac');
    const device = deviceNamed('dev-mac');

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(device.name);
    expect(screen.getByRole('img', { name: 'online' })).toBeInTheDocument();
    expect(factsOf(document, '.device-page-facts')).toEqual([`${device.hostname} · macOS · ${device.arch}`]);
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });

  it.each([
    ['ci-runner-01', 'ci-runner-01'],
    ['mac-studio-office', 'Mac-Studio-Office.local'],
    [' Mac-Studio-Office.local', 'mac-studio-office'],
  ])('does not say the name again: %j on the host %j', async (name, hostname) => {
    const device = { ...deviceNamed('dev-mac'), name, hostname };
    useDevices.setState({ devices: [device], loaded: true });
    renderPage('dev-mac');

    expect(factsOf(document, '.device-page-facts')).toEqual([`macOS · ${device.arch}`]);
    const first = document.querySelector<HTMLElement>('.device-page-facts > span')!;
    expect(within(first).getByRole('img', { name: 'online' })).toBeInTheDocument();
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });

  // A36: a device keeps itself current, so no surface names its client.
  it('names neither the client version nor its build', async () => {
    renderPage('dev-mac');
    const device = deviceNamed('dev-mac');

    expect(screen.queryByText(new RegExp(device.client_version))).not.toBeInTheDocument();
    expect(screen.queryByText(new RegExp(device.client_build!.slice(0, 8)))).not.toBeInTheDocument();
    expect(screen.queryByText(/client/i)).not.toBeInTheDocument();
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });

  it('draws one card per available agent, in the device order', async () => {
    renderPage('dev-mac');

    const names = screen.getAllByRole('heading', { level: 2 }).map((el) => el.textContent);
    expect(names).toEqual(['Claude Code', 'Codex', 'Grok Build', 'pi', 'Antigravity']);
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });

  it('asks the device for fresh windows the moment it opens', async () => {
    renderPage('dev-mac');

    await waitFor(() =>
      expect(rpc).toHaveBeenCalledWith('device.agents', { device_id: 'dev-mac' }),
    );
  });

  // A73: the rings beside the session list draw the same figures, so a page
  // that was just open leaves them nothing to ask for.
  it('leaves what the device answered for the quota rings', async () => {
    renderPage('dev-mac');

    await waitFor(() => expect(useQuota.getState().readings['dev-mac']).toBeDefined());
    const agents = useQuota.getState().readings['dev-mac']!.accounts.map((a) => a.agent);
    expect(agents).toContain('claude');
  });

  it('says when the device found no agents, and what to do about it', async () => {
    useDevices.setState({
      devices: [{ ...deviceNamed('dev-mac'), device_id: 'dev-bare', agents: [] }],
      loaded: true,
    });
    renderPage('dev-bare');

    expect(screen.getByText(strings.devicePage.noAgents)).toBeInTheDocument();
    expect(screen.getByText(strings.devicePage.noAgentsHint)).toBeInTheDocument();
  });

  it('says a device it does not know is gone', () => {
    renderPage('dev-nope');

    expect(screen.getByText(strings.devicePage.gone)).toBeInTheDocument();
    expect(rpc).not.toHaveBeenCalled();
  });
});

describe('the four shapes an account comes in', () => {
  it('draws the account line and what is left of each window', async () => {
    renderPage('dev-mac');

    const card = cardOf('Claude Code');
    expect(signInsOf(card)).toEqual(['Anthropic account · Max · Max 5x · me@example.com']);
    await waitFor(() => expect(metersOf(card)).toHaveLength(3));
    expect(metersOf(card)).toEqual([
      expect.stringMatching(/^5-hour · 84% left · back in \dh$/),
      '7-day · 46% left · back in 3d',
      '7-day · Fable · 36% left · back in 3d',
    ]);
  });

  it('draws a bar as long as what is left, in the colour of how little that is', async () => {
    renderPage('dev-mac');

    const card = cardOf('Codex');
    await waitFor(() => expect(barsOf(card)).toEqual([['last', '3%'], ['plenty', '88%']]));
    // The line over it says the same in words, so the bar itself is read to nobody.
    for (const bar of card.querySelectorAll('.quota-bar')) {
      expect(bar).toHaveAttribute('aria-hidden', 'true');
    }
  });

  it('never draws a meter for a key, and names the host it goes to', async () => {
    renderPage('dev-mac');

    const card = cardOf('pi');
    expect(signInsOf(card)).toContain('OpenAI API key · api.relay.example');
    // pi's other provider is an account, so the card has meters — but only two.
    await waitFor(() => expect(metersOf(card)).toHaveLength(2));
  });

  /**
   * A64: the device reads nothing of agy's sign-in, so the card says nothing until the reply
   * brings the Google account, with the four windows agy's usage query reports — five hours and a
   * week for each model group, the unused ones with no reset time.
   */
  it("draws Antigravity's Google account and agy's four windows only from the reply", async () => {
    // The mock's figures are of a day in September, and a window is whole again once it has reset.
    vi.spyOn(Date, 'now').mockReturnValue(1789480000000);
    vi.mocked(rpc).mockReturnValue(new Promise(() => undefined) as never);
    const waiting = renderPage('dev-mac');
    expect(cardOf('Antigravity').querySelector('.device-page-signin')).toBeNull();
    expect(cardOf('Antigravity').querySelector('.device-page-note')).toBeNull();
    waiting.unmount();

    answersWithLimits('dev-mac');
    renderPage('dev-mac');
    const card = cardOf('Antigravity');
    expect(await within(card).findByText('Google account')).toBeInTheDocument();
    await waitFor(() =>
      expect(metersOf(card)).toEqual([
        '5-hour · Gemini Models · 75% left · back in 34m',
        '7-day · Gemini Models · 88% left · back in 4d',
        '5-hour · Claude and GPT models · 100% left',
        '7-day · Claude and GPT models · 100% left',
      ]),
    );
  });

  it('draws the account line alone when the vendor exposes no windows', async () => {
    // Grok Build with its leader off: the account is read from a file, its week from the leader.
    const agents = freshAgents('dev-mac').map((agent) => (agent.agent === 'grok' ? grokAgent : agent));
    vi.mocked(rpc).mockResolvedValue({ agents } as never);
    renderPage('dev-mac');

    const card = cardOf('Grok Build');
    expect(signInsOf(card)).toEqual(['xAI account · me@example.com']);
    await waitFor(() => expect(within(card).queryByText(strings.devicePage.checking)).toBeNull());
    expect(metersOf(card)).toEqual([]);
  });

  it('says an agent signed in nowhere is not signed in', async () => {
    answersWithLimits('dev-ci');
    renderPage('dev-ci');

    expect(within(cardOf('Claude Code')).getByText(strings.devicePage.notSignedIn)).toBeInTheDocument();
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });

  it('draws nothing at all for an agent whose device never looked', async () => {
    answersWithLimits('dev-ci');
    renderPage('dev-ci');

    const card = cardOf('Grok Build');
    await waitFor(() => expect(within(cardOf('Codex')).queryByText(strings.devicePage.checking)).toBeNull());
    expect(card.querySelector('.device-page-signin')).toBeNull();
    expect(card.querySelector('.device-page-note')).toBeNull();
  });
});

describe('what stands where the meters go', () => {
  it('reads Checking… until the reply arrives', async () => {
    vi.mocked(rpc).mockReturnValue(new Promise(() => undefined) as never);
    renderPage('dev-mac');

    expect(screen.getAllByText(strings.devicePage.checking).length).toBeGreaterThan(0);
    expect(metersOf(document)).toEqual([]);
  });

  it('keeps the account line and says the quota is unavailable for an offline device', () => {
    const device = { ...deviceNamed('dev-mac'), online: false };
    useDevices.setState({ devices: [device], loaded: true });
    renderPage('dev-mac');

    const card = cardOf('Claude Code');
    expect(within(card).getByText(/^Anthropic account/)).toBeInTheDocument();
    expect(within(card).getByText(strings.devicePage.offlineQuota)).toBeInTheDocument();
    // An offline device is never asked: the request could only time out.
    expect(rpc).not.toHaveBeenCalled();
  });

  it('says the same when the gateway answers device_offline', async () => {
    vi.mocked(rpc).mockRejectedValue(
      new RequestError({ code: 'device_offline', message: 'the device is offline' }),
    );
    renderPage('dev-mac');

    await waitFor(() =>
      expect(screen.getAllByText(strings.devicePage.offlineQuota).length).toBeGreaterThan(0),
    );
  });

  it('repeats the device own words when a check failed', async () => {
    answersWithLimits('dev-ci');
    renderPage('dev-ci');

    await waitFor(() =>
      expect(screen.getByText('Codex shared daemon is not running')).toBeInTheDocument(),
    );
    expect(metersOf(cardOf('Codex'))).toEqual([]);
  });

  it('asks again when Refresh is taken', async () => {
    renderPage('dev-mac');
    await waitFor(() => expect(metersOf(document)).not.toEqual([]));

    await userEvent.click(screen.getByRole('button', { name: strings.devicePage.refresh }));

    await waitFor(() => expect(vi.mocked(rpc).mock.calls).toHaveLength(2));
  });
});

describe('the fresh windows stay on the page', () => {
  it('leaves the stored device without them, so the list never diffs against them', async () => {
    renderPage('dev-mac');
    await waitFor(() => expect(metersOf(document)).not.toEqual([]));

    for (const agent of useDevices.getState().devices[0]!.agents) {
      for (const account of agent.accounts ?? []) {
        expect(account.limits).toBeUndefined();
        expect(account.limits_error).toBeUndefined();
        expect(account.limits_checked_at).toBeUndefined();
      }
    }
  });

  it('is what the mock device list already carries', () => {
    // A64: Antigravity's account comes from agy's usage query alone, so hello carries none.
    const inHello = (agent: AgentInfo): AgentInfo => {
      if (agent.agent !== 'antigravity') return withoutLimits(agent);
      const { accounts: _accounts, ...hello } = agent;
      return hello;
    };
    expect(deviceNamed('dev-mac').agents).toEqual(freshAgents('dev-mac').map(inHello));
  });
});

/**
 * A36: the page says what the automatic update is doing and what it did wrong,
 * and a failure is the only thing a person is asked to act on.
 */
describe('the update notice on the page', () => {
  const CLIENT_BUILD = 'a'.repeat(64);
  const config = {
    public_origin: 'https://rc.example.com',
    stt: { enabled: false, languages: ['auto'] },
    push: { web_enabled: false, apns_enabled: false },
    version: '1.4.6',
    client: { version: '1.4.6', build: CLIENT_BUILD, url: '/dist/rc_client-latest.whl' },
  };

  const showDevice = (patch: Partial<Device>): void => {
    useDevices.setState({
      devices: devices.map((d) => (d.device_id === 'dev-mac' ? { ...d, ...patch } : d)),
      loaded: true,
      error: null,
      updateErrors: {},
    });
  };

  const retryButton = () => screen.getByRole('button', { name: strings.devices.retryUpdate });

  beforeEach(() => {
    useAuth.setState({ status: 'signed-in', config });
  });

  it('says nothing while nothing is happening', async () => {
    renderPage('dev-mac');

    expect(document.querySelector('.device-page-update')).toBeNull();
    expect(
      screen.queryByRole('button', { name: strings.devices.retryUpdate }),
    ).not.toBeInTheDocument();
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });

  it('says "Updating…" while the update runs, and offers nothing to press', async () => {
    showDevice({ update_state: 'updating' });
    renderPage('dev-mac');

    expect(screen.getByText(strings.devices.updating)).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: strings.devices.retryUpdate }),
    ).not.toBeInTheDocument();
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });

  it('says why it failed and asks the device again on Retry', async () => {
    showDevice({ update_state: 'failed', update_message: 'the device did not come back' });
    renderPage('dev-mac');

    expect(
      screen.getByText(strings.devices.updateFailed('the device did not come back')),
    ).toBeInTheDocument();
    await userEvent.click(retryButton());

    expect(screen.getByText(/Update mac-studio-office to 1\.4\.6\?/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: strings.devices.updateConfirm }));

    await waitFor(() =>
      expect(rpc).toHaveBeenCalledWith('device.update', {
        device_id: 'dev-mac',
        build: CLIENT_BUILD,
      }),
    );
  });

  it('disables Retry while the device is offline, and says why', async () => {
    showDevice({ update_state: 'failed', update_message: 'no', online: false });
    renderPage('dev-mac');

    expect(retryButton()).toBeDisabled();
    expect(retryButton()).toHaveAttribute('title', strings.devices.deviceOffline);
  });

  it('disables Retry while the gateway serves no wheel, and says why', async () => {
    useAuth.setState({ config: { ...config, client: undefined } });
    showDevice({ update_state: 'failed', update_message: 'no' });
    renderPage('dev-mac');

    expect(retryButton()).toBeDisabled();
    expect(retryButton()).toHaveAttribute('title', strings.devices.updateNoBuild);
    await waitFor(() => expect(rpc).toHaveBeenCalled());
  });
});
