/**
 * A71 — Settings › Connected apps: a section only on a gateway that serves the
 * list (a 404 hides it, and its address leads back to Settings), between Voice
 * and Account; M15 under its title, then a row per app — the name, Unverified
 * for an app the gateway cannot vouch for, the host, and when it was
 * connected and last used, in the interface language — or M16 for none.
 * Disconnect asks first (M22) and the row goes once the gateway has said so.
 * Any other failure to read the list is the app's usual one, with Retry. The app
 * asks at sign-in, so that Settings knows its sections by the time it opens.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { SettingsPage } from '../src/features/settings/SettingsPage';
import type { ConnectedApp } from '../src/lib/api';
import { keepMarks } from '../src/lib/pathMarks';
import { useAuth } from '../src/stores/auth';
import { useConnectedApps, useConnectedAppsLoad } from '../src/stores/connectedApps';
import { useSettings } from '../src/stores/settings';
import { signOut } from '../src/stores/signOut';
import { strings } from '../src/strings';
import { address, listedSections, navItems, renderSettings, rowTitles } from './settingsScreen';

vi.unmock('../src/features/connected-apps/connectedAppsApi');

/** Midday UTC, so the day is the same in every time zone the tests run in. */
const DEC_1 = Date.UTC(2026, 11, 1, 12);
const DEC_10 = Date.UTC(2026, 11, 10, 12);

const MAR_1 = Date.UTC(2027, 2, 1, 12);

const ASSISTANT: ConnectedApp = {
  id: 'grant-1',
  kind: 'oauth',
  name: 'Example Assistant',
  host: 'assistant.example',
  verified: true,
  created_at: DEC_1,
  last_used_at: DEC_10,
  expires_at: null,
};
const HELPER: ConnectedApp = {
  id: 'grant-2',
  kind: 'oauth',
  name: 'Example Helper',
  host: 'helper.example',
  verified: false,
  created_at: DEC_10,
  last_used_at: null,
  expires_at: null,
};
/** An access token, which has no host, is never verified, and expires. */
const TOKEN: ConnectedApp = {
  id: 'grant-3',
  kind: 'token',
  name: 'Research assistant',
  host: null,
  verified: false,
  created_at: DEC_1,
  last_used_at: null,
  expires_at: MAR_1,
};

type Reply = () => Response | Promise<Response>;

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

let calls: { path: string; method: string }[] = [];
let list: Reply = () => json({ apps: [ASSISTANT, HELPER] });
let disconnect: Reply = () => new Response(null, { status: 204 });

beforeEach(() => {
  calls = [];
  useConnectedApps.getState().reset();
  list = () => json({ apps: [ASSISTANT, HELPER] });
  disconnect = () => new Response(null, { status: 204 });
  useSettings.setState({ language: 'en' });
  useAuth.setState({ status: 'signed-in', username: 'alice', role: 'member' });
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = new URL(String(input), 'http://gateway.test').pathname;
      const method = init?.method ?? 'GET';
      calls.push({ path, method });
      if (path === '/api/connected-apps') return list();
      if (path.startsWith('/api/connected-apps/') && method === 'DELETE') return disconnect();
      return json({});
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  useSettings.setState({ language: 'en' });
});

const s = strings.settings;
const a = strings.connectedApps;
const rows = () => [...document.querySelectorAll('.connected-apps-list > li')] as HTMLElement[];
const rowOf = (name: string) => rows().find((row) => row.textContent?.includes(name)) as HTMLElement;
const listed = () => waitFor(() => expect(rows().length).toBeGreaterThan(0));

/** The app as it opens at the section's own address, where both it and Settings would ask. */
function OpenedAtSettings() {
  useConnectedAppsLoad('alice');
  return (
    <MemoryRouter initialEntries={['/settings/connected-apps']}>
      <Routes>
        <Route path="/settings/*" element={<SettingsPage />} />
      </Routes>
    </MemoryRouter>
  );
}

describe('the Connected apps section', () => {
  it('is not there on a gateway that answers 404, and its address leads back to Settings', async () => {
    list = () => json({ error: 'not_found' }, 404);
    renderSettings('/settings/connected-apps');

    await waitFor(() => expect(address()).toBe('/settings'));
    expect(navItems()).toEqual([s.general, s.voice, s.account]);
    expect(listedSections()).toEqual([s.general, s.voice, s.account]);
  });

  it('sits between Voice and Account where the gateway serves the list, with M15 in the narrow list', async () => {
    renderSettings('/settings');

    await waitFor(() => expect(navItems()).toEqual([s.general, s.voice, a.title, s.account]));
    expect(listedSections()).toEqual([s.general, s.voice, a.title, s.account]);
    const entry = within(document.querySelector('.settings-list') as HTMLElement).getByRole('link', { name: a.title });
    expect(entry).toHaveAttribute('href', '/settings/connected-apps');
    expect(entry).toHaveAccessibleDescription(a.intro);
  });

  it('is there before the gateway has answered, and does not come in later to push the others down', () => {
    list = () => new Promise<Response>(() => undefined);
    renderSettings('/settings');

    expect(navItems()).toEqual([s.general, s.voice, a.title, s.account]);
    expect(listedSections()).toEqual([s.general, s.voice, a.title, s.account]);
  });

  it('is asked for at sign-in, so that Settings opens without it on a gateway that serves none', async () => {
    list = () => json({ error: 'not_found' }, 404);
    const { rerender } = renderHook(({ account }) => useConnectedAppsLoad(account), {
      initialProps: { account: null as string | null },
    });
    expect(calls).toEqual([]);

    rerender({ account: 'alice' });
    await waitFor(() => expect(useConnectedApps.getState().status).toBe('absent'));
    expect(calls).toHaveLength(1);

    renderSettings('/settings');
    expect(navItems()).toEqual([s.general, s.voice, s.account]);
    expect(listedSections()).toEqual([s.general, s.voice, s.account]);
    await waitFor(() => expect(useConnectedApps.getState().loading).toBe(false));
  });

  it('is asked for once where the app opens at Settings', async () => {
    render(<OpenedAtSettings />);

    await listed();
    expect(calls.filter(({ path }) => path === '/api/connected-apps')).toHaveLength(1);
  });

  it('waits at its own address until the gateway has answered, rather than leading away', async () => {
    let answer: (response: Response) => void = () => {};
    list = () => new Promise<Response>((resolve) => (answer = resolve));
    renderSettings('/settings/connected-apps');

    expect(address()).toBe('/settings/connected-apps');
    expect(document.querySelector('.connected-apps .spinner')).not.toBeNull();
    answer(json({ apps: [ASSISTANT] }));
    await listed();
    expect(address()).toBe('/settings/connected-apps');
  });

  it('lists each app with its host and dates, and Unverified for the one the gateway cannot vouch for', async () => {
    renderSettings('/settings/connected-apps');
    await listed();

    expect(screen.getByRole('heading', { level: 2, name: a.title })).toBeInTheDocument();
    expect(screen.getByText(a.intro)).toBeInTheDocument();
    expect(rows()).toHaveLength(2);
    expect(rowTitles(rowOf('Example Assistant'))).toEqual(['Example Assistant']);
    expect(rowOf('Example Assistant').querySelector('.facts')?.textContent).toBe(
      ['assistant.example', a.connected('December 1, 2026'), a.lastUsed('December 10, 2026')].join(''),
    );
    expect(within(rowOf('Example Assistant')).queryByText(a.unverified)).toBeNull();
    expect(rowOf('Example Helper').querySelector('.settings-row-title')?.textContent).toBe(
      `Example Helper${a.unverified}`,
    );
    expect(rowOf('Example Helper').querySelector('.facts')?.textContent).toBe(
      ['helper.example', a.connected('December 10, 2026'), a.notUsed].join(''),
    );
    const disconnects = screen.getAllByRole('button', { name: a.disconnect });
    expect(disconnects).toHaveLength(2);
    expect(disconnects[0]).toHaveAccessibleDescription('Example Assistant');
    // On a card that is glass, a button is not.
    expect(disconnects[0]?.className).not.toMatch(/glass/);
  });

  it('says so when no app is connected', async () => {
    list = () => json({ apps: [] });
    renderSettings('/settings/connected-apps');

    expect(await screen.findByText(a.empty)).toBeInTheDocument();
    expect(rows()).toHaveLength(0);
  });

  it('says any other failure in the app’s words, under its own name, and reads the list again on Retry', async () => {
    list = () => json({ ok: false, error: { code: 'internal', message: 'boom' } }, 500);
    renderSettings('/settings/connected-apps');

    expect(await screen.findByRole('alert')).toHaveTextContent(strings.errors.generic);
    expect(navItems()).toEqual([s.general, s.voice, a.title, s.account]);
    list = () => json({ apps: [ASSISTANT] });
    await userEvent.setup().click(screen.getByRole('button', { name: strings.common.retry }));

    await listed();
    expect(rows()).toHaveLength(1);
  });

  it('asks before disconnecting, and leaves the app where it was on Cancel', async () => {
    const user = userEvent.setup();
    renderSettings('/settings/connected-apps');
    await listed();
    await user.click(within(rowOf('Example Helper')).getByRole('button', { name: a.disconnect }));

    const dialog = screen.getByRole('dialog', { name: a.disconnect });
    expect(within(dialog).getByText(a.disconnectConfirm('Example Helper'))).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: strings.common.cancel }));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(rows()).toHaveLength(2);
    expect(calls.some((call) => call.method === 'DELETE')).toBe(false);
  });

  it('disconnects on confirm and takes the row away once the gateway has said so', async () => {
    const user = userEvent.setup();
    renderSettings('/settings/connected-apps');
    await listed();
    await user.click(within(rowOf('Example Helper')).getByRole('button', { name: a.disconnect }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: a.disconnect }));

    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(calls.filter((call) => call.method === 'DELETE')).toEqual([
      { path: '/api/connected-apps/grant-2', method: 'DELETE' },
    ]);
    expect(rows().map((row) => row.querySelector('.connected-apps-name')?.textContent)).toEqual(['Example Assistant']);
  });

  it('takes the row away when the gateway no longer knew the app', async () => {
    disconnect = () => json({ error: 'not_found' }, 404);
    const user = userEvent.setup();
    renderSettings('/settings/connected-apps');
    await listed();
    await user.click(within(rowOf('Example Assistant')).getByRole('button', { name: a.disconnect }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: a.disconnect }));

    await waitFor(() => expect(rows()).toHaveLength(1));
  });

  it('keeps the dialog and the row when the gateway refuses, and says so', async () => {
    disconnect = () => json({ ok: false, error: { code: 'internal', message: 'boom' } }, 500);
    const user = userEvent.setup();
    renderSettings('/settings/connected-apps');
    await listed();
    await user.click(within(rowOf('Example Assistant')).getByRole('button', { name: a.disconnect }));
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: a.disconnect }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(strings.errors.generic);
    expect(rows()).toHaveLength(2);
  });

  it('reads in 中文, dates included, when the interface is Chinese', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    renderSettings('/settings/connected-apps');
    await listed();

    expect(screen.getByRole('heading', { level: 2, name: '已连接应用' })).toBeInTheDocument();
    expect(
      screen.getByText('你通过 MCP 连接到随码账号的应用。它们可以按连接时页面所述使用你的电脑和会话。'),
    ).toBeInTheDocument();
    expect(rowOf('Example Assistant').querySelector('.facts')?.textContent).toBe(
      ['assistant.example', '连接于 2026年12月1日', '上次使用于 2026年12月10日'].join(''),
    );
    expect(rowOf('Example Helper').textContent).toContain('未验证');
    expect(rowOf('Example Helper').textContent).toContain('尚未使用');
    await userEvent.setup().click(within(rowOf('Example Helper')).getByRole('button', { name: '断开' }));
    expect(screen.getByText('断开 Example Helper？它将无法再使用你的账号。')).toBeInTheDocument();
  });

  it('forgets the account’s apps at sign-out', async () => {
    renderSettings('/settings/connected-apps');
    await listed();

    signOut();
    expect(useConnectedApps.getState()).toMatchObject({ status: 'unknown', apps: [] });
  });
});

/** jsdom lays nothing out, so the large-text rules are read from the stylesheet. */
describe('a row with large text', () => {
  const css = ['features/connected-apps/connected-apps.css', 'components/ui.css']
    .map((path) => readFileSync(join(process.cwd(), 'src', path), 'utf8'))
    .join('\n')
    .replace(/\/\*[\s\S]*?\*\//g, '');
  const rule = (selector: string): string => {
    const at = css.indexOf(`${selector} {`);
    expect(at, `${selector} has no rule`).toBeGreaterThan(-1);
    return css.slice(at, css.indexOf('}', at));
  };

  it('grows Disconnect and the badge with their words, and breaks a long name or host anywhere', () => {
    expect(rule('.connected-apps-disconnect.btn.small')).toMatch(/white-space: normal/);
    expect(rule('.connected-apps-disconnect.btn.small')).toMatch(/height: auto/);
    expect(rule('.connected-apps-title .badge')).toMatch(/height: auto/);
    expect(rule('.connected-apps-name,\n.connected-apps-host')).toMatch(/overflow-wrap: anywhere/);
  });

  it('grows the token’s name field and Copy with their words, and breaks the token and the URL anywhere', () => {
    expect(rule('.connected-apps-token-form .field')).toMatch(/height: auto/);
    expect(rule('.connected-apps-copy-row')).toMatch(/flex-wrap: wrap/);
    expect(rule('.connected-apps-copy-value')).toMatch(/overflow-wrap: anywhere/);
    expect(rule('.connected-apps-copy .btn.small')).toMatch(/white-space: normal/);
  });

  // A wrapped date line once started on a "·" that hung left of the text.
  it('starts and ends no wrapped line on a dot: each dot is in the gap before its part, and clipped at a line’s edge', () => {
    expect(rule('.facts')).toMatch(/flex-wrap: wrap/);
    expect(rule('.facts')).toMatch(/overflow: hidden/);
    const dot = rule('.facts > span + span::before');
    expect(dot).toMatch(/content: '·'/);
    expect(dot).toMatch(/position: absolute/);
    // Half the gap back from the part, so it takes no room at the end of a line.
    expect(dot).toMatch(/left: calc\(var\(--sp-3\) \/ -2\)/);
    expect(rule('.facts')).toMatch(/column-gap: var\(--sp-3\)/);
    // A word wider than the line breaks inside rather than run under the clip.
    expect(rule('.facts > span')).toMatch(/overflow-wrap: anywhere/);
  });
});

/** Access tokens, for assistants that take a key instead of a sign-in page. */
describe('access tokens in Connected apps', () => {
  const NEW_TOKEN = 'sco_pat_3q2-7wEXAMPLEexampleEXAMPLEexampleEXAMPLE0';
  let created: Reply = () =>
    json({ id: 'grant-9', name: 'Muse', token: NEW_TOKEN, expires_at: MAR_1, created_at: DEC_10 }, 201);
  let posted: unknown[] = [];

  beforeEach(() => {
    posted = [];
    created = () => json({ id: 'grant-9', name: 'Muse', token: NEW_TOKEN, expires_at: MAR_1, created_at: DEC_10 }, 201);
    list = () => json({ apps: [ASSISTANT, TOKEN] });
    const gateway = vi.mocked(fetch);
    const answer = gateway.getMockImplementation();
    gateway.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = new URL(String(input), 'http://gateway.test').pathname;
      if (path === '/api/connected-apps/tokens' && init?.method === 'POST') {
        posted.push(JSON.parse(String(init.body)));
        return created();
      }
      return answer!(input, init);
    });
  });

  afterEach(() => {
    useAuth.setState({ config: null });
  });

  const openCreate = async (user: ReturnType<typeof userEvent.setup>) => {
    renderSettings('/settings/connected-apps');
    await listed();
    await user.click(screen.getByRole('button', { name: a.createToken }));
    return screen.getByRole('dialog', { name: a.createToken });
  };

  it('marks a token Access token, not Unverified, with no host and the day it expires', async () => {
    renderSettings('/settings/connected-apps');
    await listed();

    const row = rowOf('Research assistant');
    expect(row.querySelector('.settings-row-title')?.textContent).toBe(`Research assistant${a.accessToken}`);
    expect(within(row).queryByText(a.unverified)).toBeNull();
    expect(row.querySelector('.facts')?.textContent).toBe(
      [a.connected('December 1, 2026'), a.notUsed, a.expires('March 1, 2027')].join(''),
    );
    expect(row.querySelector('.connected-apps-host')).toBeNull();
    expect(within(row).getByRole('button', { name: a.disconnect })).toBeInTheDocument();
  });

  it('offers Create access token under the list, with what it is for', async () => {
    renderSettings('/settings/connected-apps');
    await listed();

    const create = screen.getByRole('button', { name: a.createToken });
    expect(create).toHaveAccessibleDescription(a.createTokenNote);
  });

  it('asks for a name and says what the assistant will be able to do, in the order the contract gives', async () => {
    const user = userEvent.setup();
    const dialog = await openCreate(user);

    const name = within(dialog).getByLabelText(a.tokenName);
    expect(name).toHaveFocus();
    expect(name).toHaveAttribute('maxlength', '60');
    expect(within(dialog).getByRole('button', { name: a.create })).toBeDisabled();
    await user.type(name, '  Muse ');
    expect(within(dialog).getByRole('button', { name: a.create })).toBeEnabled();
    const words = [...dialog.querySelectorAll('.modal-body p, .modal-body label, .modal-body li')].map(
      (node) => node.textContent,
    );
    expect(words).toEqual([
      a.createTokenNote,
      a.tokenName,
      strings.connect.ableTo,
      strings.connect.see,
      strings.connect.start,
      strings.connect.answer,
      strings.connect.stop,
      strings.connect.where('Muse'),
      keepMarks(strings.connect.nothingSent),
    ]);
    expect([...dialog.querySelectorAll('.modal-foot button')].map((b) => b.textContent)).toEqual([
      strings.connect.cancel,
      a.create,
    ]);
  });

  it('creates the token, shows it once with Copy and the server URL, and lists it', async () => {
    useAuth.setState({ config: { public_origin: 'https://sidecode.example/' } as never });
    const user = userEvent.setup();
    const dialog = await openCreate(user);
    await user.type(within(dialog).getByLabelText(a.tokenName), ' Muse ');
    list = () => json({ apps: [{ ...TOKEN, id: 'grant-9', name: 'Muse', created_at: DEC_10 }, ASSISTANT, TOKEN] });
    await user.click(within(dialog).getByRole('button', { name: a.create }));

    expect(await within(dialog).findByText(a.copyTokenNow)).toBeInTheDocument();
    expect(posted).toEqual([{ name: 'Muse' }]);
    expect(within(dialog).getByLabelText(a.accessToken)).toHaveTextContent(NEW_TOKEN);
    expect(within(dialog).getByLabelText(a.serverUrl)).toHaveTextContent('https://sidecode.example/mcp');
    const [copyToken, copyUrl] = within(dialog).getAllByRole('button', { name: strings.common.copy });
    expect(copyToken).toHaveFocus();
    // Each has room for Copied from the start, so the token beside it does not break anew.
    for (const copy of [copyToken, copyUrl]) expect(copy).toHaveAttribute('data-widest', strings.common.copied);
    // user-event stands in for the clipboard, and keeps what was written last.
    await user.click(copyToken!);
    expect(await navigator.clipboard.readText()).toBe(NEW_TOKEN);
    await user.click(copyUrl!);
    expect(await navigator.clipboard.readText()).toBe('https://sidecode.example/mcp');
    expect(within(dialog).getAllByRole('button', { name: strings.common.copied })).toHaveLength(2);

    await user.click(within(dialog).getByRole('button', { name: strings.common.done }));
    expect(screen.queryByRole('dialog')).toBeNull();
    await waitFor(() => expect(rowOf('Muse')).toBeDefined());
  });

  it('names this page’s origin as the server where the gateway reports none', async () => {
    const user = userEvent.setup();
    const dialog = await openCreate(user);
    await user.type(within(dialog).getByLabelText(a.tokenName), 'Muse');
    await user.click(within(dialog).getByRole('button', { name: a.create }));

    expect(await within(dialog).findByLabelText(a.serverUrl)).toHaveTextContent(`${window.location.origin}/mcp`);
  });

  it('says the gateway’s own sentence when the account already has ten tokens, and keeps the form', async () => {
    created = () =>
      json({ ok: false, error: { code: 'conflict', message: 'You can have at most 10 access tokens.' } }, 409);
    const user = userEvent.setup();
    const dialog = await openCreate(user);
    await user.type(within(dialog).getByLabelText(a.tokenName), 'Muse');
    await user.click(within(dialog).getByRole('button', { name: a.create }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent('You can have at most 10 access tokens.');
    expect(within(dialog).getByLabelText(a.tokenName)).toHaveValue('Muse');
    expect(within(dialog).getByRole('button', { name: a.create })).toBeEnabled();
  });

  it('says any other refusal in the app’s words', async () => {
    created = () => json({ ok: false, error: { code: 'internal', message: 'boom' } }, 500);
    const user = userEvent.setup();
    const dialog = await openCreate(user);
    await user.type(within(dialog).getByLabelText(a.tokenName), 'Muse');
    await user.click(within(dialog).getByRole('button', { name: a.create }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(strings.errors.generic);
  });

  it('sends nothing on Cancel', async () => {
    const user = userEvent.setup();
    const dialog = await openCreate(user);
    await user.type(within(dialog).getByLabelText(a.tokenName), 'Muse');
    await user.click(within(dialog).getByRole('button', { name: strings.connect.cancel }));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(posted).toEqual([]);
  });

  it('reads in 中文', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    const user = userEvent.setup();
    renderSettings('/settings/connected-apps');
    await listed();

    const row = rowOf('Research assistant');
    expect(row.textContent).toContain('访问令牌');
    expect(row.textContent).toContain('到期于 2027年3月1日');
    await user.click(screen.getByRole('button', { name: '创建访问令牌' }));
    const dialog = screen.getByRole('dialog', { name: '创建访问令牌' });
    expect(
      within(dialog).getByText(
        '适用于要求填写 API 密钥、而不是通过登录页连接的助手。它只能用于此网关的 MCP 服务，90 天后过期。',
      ),
    ).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText('名称'), 'Muse');
    expect(within(dialog).getByText('它发送的内容经由此网关发到你的电脑，由 Coding Agent 处理，再发送给该 Agent 所设置的 AI 服务。它从会话中读取的内容会发给 Muse。')).toBeInTheDocument();
    expect([...dialog.querySelectorAll('.modal-foot button')].map((b) => b.textContent)).toEqual(['取消', '创建']);
    await user.click(within(dialog).getByRole('button', { name: '创建' }));

    expect(await within(dialog).findByText('请现在复制此令牌，之后将无法再次查看。')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('服务器地址')).toBeInTheDocument();
    expect(within(dialog).getAllByRole('button', { name: '复制' })).toHaveLength(2);
    expect(within(dialog).getByRole('button', { name: '完成' })).toBeInTheDocument();
  });
});
