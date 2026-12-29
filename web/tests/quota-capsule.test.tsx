/**
 * The quota rings in the chat sidebar's bar and the panel they open (`QuotaCapsule`, `QuotaPanel`):
 * drawn once there is a ring to draw, named with their numbers, and in words in the panel; and when
 * the device is asked for a newer reading: on coming to the front, at the end of a turn, on opening
 * the panel, and never on a timer. What a reading holds and how old it may be is the store's
 * (tests/quota.test.ts); which rings and which words, tests/quota-rings.test.ts.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QuotaCapsule } from '../src/features/chat/QuotaCapsule';
import { QuotaPanel } from '../src/features/chat/QuotaPanel';
import { RequestError } from '../src/lib/ws';
import type { AgentAccount, AgentInfo } from '../src/protocol/types';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useQuota } from '../src/stores/quota';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { claudeAgent, codexAgent, devices, grokAgent, sessions } from '../mock/fixtures';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const NOW = new Date(2026, 11, 23, 14, 0).getTime();
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

const withAccounts = (agent: AgentInfo, accounts: AgentAccount[]): AgentInfo => ({ ...agent, accounts });

const claude = withAccounts(claudeAgent, [
  {
    provider: 'anthropic',
    method: 'account',
    plan: 'max',
    tier: 'Max 5x',
    limits: [
      { window_minutes: 300, used_percent: 26, resets_at: NOW + 2 * HOUR },
      { window_minutes: 10_080, used_percent: 81, resets_at: NOW + 72 * HOUR },
      { window_minutes: 10_080, scope: 'Fable', used_percent: 96, resets_at: NOW + 72 * HOUR },
    ],
  },
]);

const codex = withAccounts(codexAgent, [
  {
    provider: 'openai',
    method: 'account',
    plan: 'plus',
    limits: [{ window_minutes: 300, used_percent: 50, resets_at: NOW + HOUR }],
  },
  { provider: 'relay', method: 'api_key', endpoint: 'api.relay.example' },
]);

const keyOnly = withAccounts(codexAgent, [{ provider: 'openai', method: 'api_key' }]);

/** What the next `device.agents` is answered with, once the test says so. */
function heldAnswer() {
  let resolve: (value: { agents: AgentInfo[] }) => void = () => undefined;
  rpcMock.mockImplementationOnce(() => new Promise((ok) => (resolve = ok)));
  return (agents: AgentInfo[]) => act(async () => resolve({ agents }));
}

const refuse = () =>
  rpcMock.mockRejectedValueOnce(new RequestError({ code: 'device_error', message: 'busy' }));

let focused = true;
const bring = (toFront: boolean) =>
  act(async () => {
    focused = toFront;
    window.dispatchEvent(new Event(toFront ? 'focus' : 'blur'));
  });

const passTime = (ms: number) => vi.setSystemTime(Date.now() + ms);
const settle = () => act(async () => undefined);
const setOnline = (online: boolean) =>
  act(() => useDevices.setState({ devices: devices.map((d) => ({ ...d, online })), loaded: true }));

const asked = (): string[] =>
  rpcMock.mock.calls
    .filter(([type]) => type === 'device.agents')
    .map(([, params]) => (params as { device_id: string }).device_id);

const page = (props: Partial<Parameters<typeof QuotaCapsule>[0]> = {}) => (
  <>
    <QuotaCapsule deviceId="dev-mac" agent="claude" upright={false} {...props} />
    <button type="button">elsewhere</button>
  </>
);
const show = (props?: Parameters<typeof page>[0]) => render(page(props));

const box = (left: number, top: number, width: number, height: number): DOMRect => {
  const edges = { x: left, y: top, left, top, right: left + width, bottom: top + height };
  return { ...edges, width, height, toJSON: () => edges };
};

/** Where the capsule is and how tall the panel would be, in jsdom's window of 1024 by 768. */
const measured = (capsuleAt: DOMRect, panelHeight: number) =>
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function rect(this: HTMLElement) {
    return this.classList.contains('quota-panel') ? box(0, 0, 300, panelHeight) : capsuleAt;
  });

/** The capsule over a reading taken this long ago, with nothing more to ask. */
const showReading = async (agents: AgentInfo[] = [claude, codex], age = 0) => {
  useQuota.getState().keep('dev-mac', agents, NOW - age);
  const view = show();
  await settle();
  return view;
};

const capsule = () => screen.getByRole('button', { name: new RegExp(strings.quota.open) });
const rings = () => document.querySelectorAll('.quota-ring');
const panel = () => screen.getByRole('dialog', { name: strings.quota.title });
const openPanel = async () => {
  await userEvent.click(capsule());
  return panel();
};

/** The panel's line for each window, its facts put together with the dot the stylesheet draws. */
const lines = () =>
  [...panel().querySelectorAll('.quota-left-line > .facts')].map((line) =>
    [...line.children].map((fact) => fact.textContent).join(' · '),
  );

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
  focused = true;
  vi.spyOn(document, 'hasFocus').mockImplementation(() => focused);
  rpcMock.mockReset();
  rpcMock.mockResolvedValue({ agents: [claude, codex] });
  useQuota.getState().reset();
  useConnection.setState({ status: 'open' });
  useDevices.setState({ devices: devices.map((d) => ({ ...d, online: true })), loaded: true });
  useSessions.setState({ sessions: Object.fromEntries(sessions.map((s) => [keyOf(s), s])), loaded: true });
  useSettings.setState({ language: 'en' });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  useConnection.setState({ status: 'closed' });
  useSettings.setState({ language: 'en' });
});

describe('the rings', () => {
  it('come once the first reading does', async () => {
    const answer = heldAnswer();
    show();
    expect(rings()).toHaveLength(0);
    expect(screen.queryByRole('button', { name: new RegExp(strings.quota.open) })).toBeNull();

    await answer([claude, codex]);

    expect(rings()).toHaveLength(2);
    expect(capsule()).toHaveAttribute('aria-expanded', 'false');
  });

  it('are not drawn where every account is a key, nor without a computer', async () => {
    const { unmount } = await showReading([keyOnly]);
    expect(rings()).toHaveLength(0);
    unmount();

    show({ deviceId: null });
    await settle();
    expect(rings()).toHaveLength(0);
    expect(asked()).toEqual([]);
  });

  it('start with the agent of the conversation, and are named with their numbers', async () => {
    useQuota.getState().keep('dev-mac', [claude, codex], NOW);
    show({ agent: 'codex' });
    await settle();

    expect([...rings()].map((ring) => ring.querySelector('[data-agent]')?.getAttribute('data-agent'))).toEqual([
      'codex',
      'claude',
    ]);
    expect(capsule()).toHaveAccessibleName(
      "What's left, Codex 5-hour 50% left; Claude Code 5-hour 74% left, 7-day 19% left",
    );
  });

  it('pale once their computer is offline, or a newer reading did not come', async () => {
    await showReading();
    expect(rings()[0]).not.toHaveClass('dimmed');

    setOnline(false);
    expect(rings()[0]).toHaveClass('dimmed');

    // Back, and the reading is too old by now, but the computer does not answer.
    passTime(10 * MINUTE);
    refuse();
    setOnline(true);
    await settle();
    expect(asked()).toEqual(['dev-mac']);
    expect(rings()[0]).toHaveClass('dimmed');

    await bring(false);
    await bring(true);
    expect(rings()[0]).not.toHaveClass('dimmed');
  });
});

describe('the panel', () => {
  it('says what is left of every window, the ones of one model included, and when it was read', async () => {
    await showReading(undefined, 3 * MINUTE);
    rpcMock.mockReturnValue(new Promise(() => undefined));
    // A reading of three minutes is old enough to ask again for the panel.
    const text = (await openPanel()).textContent ?? '';

    expect(asked()).toEqual(['dev-mac']);
    expect(text).toContain('Claude CodeMax 5x');
    expect(text).toContain('Codex');
    expect(text).toContain('OpenAI · Plus');
    expect(text).toContain('API key');
    expect(lines()).toEqual([
      '5-hour · 74% left · back in 2h',
      '7-day · 19% left · back in 3d',
      '7-day · Fable · 4% left · back in 3d',
      '5-hour · 50% left · back in 1h',
    ]);
    expect(within(panel()).getByRole('status')).toHaveTextContent(strings.quota.reading);
    expect([...panel().querySelectorAll('.quota-bar')].map((bar) => bar.getAttribute('data-level'))).toEqual([
      'plenty',
      'low',
      'last',
      'plenty',
    ]);
  });

  it('does not ask again for a reading a minute old, and says how old it is', async () => {
    await showReading(undefined, MINUTE);

    expect(within(await openPanel()).getByRole('status')).toHaveTextContent('Read 1m ago');
    expect(asked()).toEqual([]);
  });

  it('counts a window whose time has passed as whole', async () => {
    await showReading();
    passTime(3 * HOUR);
    setOnline(false);

    await openPanel();
    expect(lines()).toContain('5-hour · 100% left');
  });

  it('says when the computer is offline, and does not ask it', async () => {
    setOnline(false);
    await showReading(undefined, 2 * HOUR);
    const status = within(await openPanel()).getByRole('status');

    expect(status).toHaveTextContent(strings.compose.offline);
    expect(status).toHaveTextContent('Read 2h ago');
    expect(asked()).toEqual([]);
  });

  it('says when a newer reading did not come, and drops that once one does', async () => {
    await showReading(undefined, 2 * MINUTE);
    refuse();
    await openPanel();
    await settle();
    expect(within(panel()).getByRole('status')).toHaveTextContent(strings.quota.failed);
    expect(within(panel()).getByRole('status')).toHaveTextContent('Read 2m ago');

    await userEvent.keyboard('{Escape}');
    await openPanel();
    await settle();
    expect(within(panel()).getByRole('status')).not.toHaveTextContent(strings.quota.failed);
    expect(within(panel()).getByRole('status')).toHaveTextContent(/^Read (just )?now/);
  });

  it('says which account could not be read', async () => {
    const mute = withAccounts(codexAgent, [
      { provider: 'openai', method: 'account', plan: 'plus', limits_error: 'Codex did not answer.' },
    ]);
    await showReading([claude, mute]);

    const account = within(await openPanel()).getByRole('heading', { name: /Codex/ }).closest('section');
    expect(account).toHaveTextContent(strings.quota.failed);
  });

  it('leaves out an account it knows nothing of but the name, and says so where that is all of them', async () => {
    const bare = withAccounts(grokAgent, [{ provider: 'xai', method: 'account' }]);
    const { unmount } = await showReading([claude, bare, codex]);
    const names = () => within(panel()).queryAllByRole('heading', { level: 3 }).map((name) => name.textContent);
    await openPanel();
    expect(names()).toEqual(['Claude CodeMax 5x', 'CodexOpenAI · Plus', 'Codexrelay · API key']);
    unmount();

    // No capsule opens this one: there is no ring to draw either.
    useQuota.getState().keep('dev-mac', [bare], NOW);
    const reading = useQuota.getState().readings['dev-mac']!;
    const rest = { anchor: { current: null }, align: 'end', agent: null, online: true, failed: false } as const;
    render(<QuotaPanel id="left" deviceId="dev-mac" reading={reading} onClose={() => undefined} {...rest} />);
    expect(names()).toEqual([]);
    expect(panel()).toHaveTextContent(strings.quota.none);
  });

  it('takes the focus and gives it back, and closes as a menu does', async () => {
    await showReading();
    for (const key of ['{Escape}', '{Tab}']) {
      expect(await openPanel()).toHaveFocus();
      expect(capsule()).toHaveAttribute('aria-controls', panel().id);
      await userEvent.keyboard(key);
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(capsule()).toHaveFocus();
    }

    await openPanel();
    await userEvent.click(capsule());
    expect(screen.queryByRole('dialog')).toBeNull();

    await openPanel();
    await userEvent.click(screen.getByRole('button', { name: 'elsewhere' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: 'elsewhere' })).toHaveFocus();
  });

  it('lies over the rows, or beside the rail from the edge of its capsule, and inside the window', async () => {
    measured(box(192, 14, 62, 40), 320);
    const { unmount } = await showReading();
    expect((await openPanel()).style).toMatchObject({ left: '8px', top: '60px', maxHeight: '700px' });
    unmount();

    measured(box(14, 158, 40, 62), 900);
    show({ upright: true });
    expect((await openPanel()).style).toMatchObject({ left: '14px', top: '226px', maxHeight: '534px' });
  });

  it('closes on moving to a conversation of another computer, and stays closed there', async () => {
    useQuota.getState().keep('dev-ci', [codex], NOW);
    const { rerender } = await showReading();
    await openPanel();

    rerender(page({ deviceId: 'dev-ci', agent: 'codex' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(capsule()).toHaveAttribute('aria-expanded', 'false');

    rerender(page());
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('is in Chinese when the interface is', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    await showReading();

    expect((await openPanel()).textContent).toContain('还剩多少额度');
    expect(lines()).toContain('5 小时 · 还剩 74% · 2 小时后恢复');
  });
});

describe('when the computer is asked', () => {
  const turn = (sessionId: string, running: boolean) => {
    const found = sessions.find((s) => s.session_id === sessionId)!;
    act(() =>
      useSessions.getState().upsert({
        ...found,
        state: running ? 'running' : 'idle',
        turn: running ? { turn_id: 'turn-9', started_at: NOW } : null,
      }),
    );
  };

  it('is on opening the page and on coming back to it, if the reading is older than five minutes', async () => {
    show();
    await settle();
    expect(asked()).toEqual(['dev-mac']);

    await bring(false);
    passTime(5 * MINUTE);
    await bring(true);
    expect(asked()).toHaveLength(1);

    await bring(false);
    passTime(MINUTE);
    await bring(true);
    expect(asked()).toHaveLength(2);
  });

  it('is once the socket is open, which on a page that loads is after the devices are known', async () => {
    useConnection.setState({ status: 'connecting' });
    show();
    await settle();
    expect(asked()).toEqual([]);

    act(() => useConnection.setState({ status: 'open' }));
    await settle();
    expect(asked()).toEqual(['dev-mac']);
  });

  it('is at the end of a turn on that computer, and not of one elsewhere', async () => {
    await showReading();
    passTime(6 * MINUTE);
    turn('ses-push', true);
    expect(asked()).toEqual([]);

    const elsewhere = sessions.find((s) => s.device_id !== 'dev-mac')!.session_id;
    turn(elsewhere, true);
    turn(elsewhere, false);
    expect(asked()).toEqual([]);

    turn('ses-push', false);
    await settle();
    expect(asked()).toEqual(['dev-mac']);
  });

  it('is never by itself, nor behind another window, nor where the sidebar is not drawn', async () => {
    const { unmount } = await showReading();
    passTime(HOUR);
    await settle();
    expect(asked()).toEqual([]);

    await bring(false);
    turn('ses-push', true);
    turn('ses-push', false);
    expect(asked()).toEqual([]);
    unmount();

    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    focused = true;
    show();
    await settle();
    expect(asked()).toEqual([]);
  });
});
