/**
 * A71 — `/connect`, where an app sends the browser to connect it through MCP:
 * the app's spinner while the gateway reads the request, the question in the
 * frozen words for a verified app and, for one nobody vouches for, the
 * caution too; for a request the gateway will not trust, M13 and nothing
 * else. Allow and Cancel, and a refusal the gateway sends straight back, all
 * leave for the address the gateway answered with, and only for an http or
 * https one. Signed out, the login card comes back to `/connect` with the query
 * exactly as the app sent it; "Use another account" signs out and does the
 * same.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { App } from '../src/App';
import { ConnectPage } from '../src/features/connect/ConnectPage';
import { redirectTo } from '../src/lib/redirect';
import { useAuth } from '../src/stores/auth';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
import { readSettingsFor, useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { Address } from './Address';

vi.mock('../src/lib/redirect', () => ({ redirectTo: vi.fn() }));

class SilentSocket {
  close(): void {}
  send(): void {}
}

/** What Claude Code or claude.ai would send: every value the gateway checks, escaped as a browser leaves it. */
const QUERY =
  '?response_type=code&client_id=https%3A%2F%2Fassistant.example%2Foauth%2Fclient.json' +
  '&redirect_uri=https%3A%2F%2Fassistant.example%2Foauth%2Fcallback' +
  '&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM&code_challenge_method=S256' +
  '&state=af0ifjsldkj&scope=sidecode&resource=https%3A%2F%2Fgateway.test%2Fmcp';

const VERIFIED = { name: 'Example Assistant', host: 'assistant.example', verified: true };
const UNVERIFIED = { name: 'Example Helper', host: 'helper.example', verified: false };
const ALLOWED = 'https://assistant.example/oauth/callback?code=c0de&state=af0ifjsldkj&iss=https%3A%2F%2Fgateway.test';
const DENIED =
  'https://assistant.example/oauth/callback?error=access_denied&state=af0ifjsldkj&iss=https%3A%2F%2Fgateway.test';

type Reply = (init?: RequestInit) => Response | Promise<Response>;

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

let calls: { path: string; search: string; method: string; body: Record<string, unknown> }[] = [];
let signedIn = true;
let replies: Record<string, Reply> = {};

const refuse = (status: number, body: unknown = { error: 'invalid_request' }) => json(body, status);
const ready = (client = VERIFIED) => json({ request: 'ticket-1', client, account: 'alice' });

/** The gateway: signed in as alice unless a test says otherwise, with a valid request waiting. */
function defaults(): Record<string, Reply> {
  return {
    '/api/health': () => json({ ok: true, version: '0.1.0', protocol: 1, auth: { mode: 'password', registration_open: true } }),
    '/api/config': () => json({ public_origin: 'https://gateway.test', stt: { enabled: false, languages: ['auto'] }, push: { web_enabled: false, apns_enabled: false }, version: '0.1.0' }),
    '/api/session': () =>
      signedIn ? json({ ok: true, user: { username: 'alice', role: 'member' }, exp: 0 }) : refuse(401, { error: { code: 'unauthorized' } }),
    '/api/login': () => {
      signedIn = true;
      return json({ ok: true, token: 't', exp: 0, user: { username: 'alice', role: 'member' } });
    },
    '/api/logout': () => {
      signedIn = false;
      return json({ ok: true });
    },
    '/api/connect/request': () => (signedIn ? ready() : refuse(401, { error: { code: 'unauthorized' } })),
    '/api/connect/decision': (init) =>
      json({ redirect: JSON.parse(String(init?.body)).allow === true ? ALLOWED : DENIED }),
  };
}

beforeEach(() => {
  calls = [];
  signedIn = true;
  replies = defaults();
  vi.mocked(redirectTo).mockReset();
  readSettingsFor(null);
  useSettings.setState({ language: 'en' });
  useAuth.setState({ status: 'signed-in', username: 'alice', role: 'member', config: null, version: null });
  useSessions.setState({ loaded: true, sessions: {} });
  useDevices.setState({ devices: [], loaded: true, updateErrors: {} });
  vi.stubGlobal('WebSocket', SilentSocket);
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), 'http://gateway.test');
      calls.push({
        path: url.pathname,
        search: url.search,
        method: init?.method ?? 'GET',
        body: JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>,
      });
      return (replies[url.pathname] ?? (() => json({})))(init);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  useSettings.setState({ language: 'en' });
});

const c = strings.connect;
const requests = () => calls.filter((call) => call.path === '/api/connect/request');
const decisions = () => calls.filter((call) => call.path === '/api/connect/decision');
const button = (name: string) => screen.getByRole('button', { name });

/** The page alone, signed in, as `App` routes it. */
function openPage(search = QUERY) {
  return render(
    <MemoryRouter initialEntries={[`/connect${search}`]}>
      <Routes>
        <Route path="/connect" element={<ConnectPage />} />
      </Routes>
      <Address />
    </MemoryRouter>,
  );
}

/** The whole app, from the session probe on. */
function openApp(path: string) {
  useAuth.setState({ status: 'unknown', username: null, role: null });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Address />
    </MemoryRouter>,
  );
}

const address = () => screen.getByTestId('address').textContent;

describe('/connect, signed in', () => {
  it("shows the app's spinner, and none of the question, while the gateway reads the request", async () => {
    replies['/api/connect/request'] = () => new Promise<Response>(() => {});
    openPage();

    const main = await screen.findByRole('main');
    expect(main).toHaveAttribute('aria-busy', 'true');
    expect(main.querySelector('.spinner')).not.toBeNull();
    expect(main).toHaveTextContent(strings.common.loading);
    expect(screen.queryByRole('heading')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('asks the gateway with the query exactly as the app sent it', async () => {
    openPage();

    await screen.findByRole('heading', { level: 1 });
    expect(requests().map((call) => call.search)).toEqual([QUERY]);
  });

  it('asks about a verified app in the frozen words, with no caution', async () => {
    openPage();

    expect(await screen.findByRole('heading', { level: 1, name: c.title('Example Assistant') })).toBeInTheDocument();
    for (const words of [
      c.asking('Example Assistant', 'assistant.example', 'alice'),
      c.ableTo,
      c.where('Example Assistant'),
      c.nothingSent,
    ]) {
      expect(screen.getByText(words)).toBeInTheDocument();
    }
    const abilities = screen.getByRole('list', { name: c.ableTo });
    expect(within(abilities).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      c.see,
      c.start,
      c.answer,
      c.stop,
    ]);
    expect(screen.queryByText(c.unverified)).toBeNull();
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual([c.cancel, c.allow, c.otherAccount]);
    expect(button(c.allow)).toHaveClass('ink-glass');
    expect(document.activeElement).toBe(document.body);
  });

  it('cautions about an app the gateway cannot verify, after who is asking and before what it can do', async () => {
    replies['/api/connect/request'] = () => ready(UNVERIFIED);
    openPage();

    const caution = await screen.findByText(c.unverified);
    const lead = screen.getByText(c.asking('Example Helper', 'helper.example', 'alice'));
    const able = screen.getByText(c.ableTo);
    expect(lead.compareDocumentPosition(caution) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(caution.compareDocumentPosition(able) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each([
    ['a client or return address the gateway will not trust', 400],
    ['a gateway whose connector is off', 404],
  ])('says only that the request is not valid for %s (%i)', async (_what, status) => {
    replies['/api/connect/request'] = () => refuse(status);
    openPage();

    expect(await screen.findByText(c.invalid)).toBeInTheDocument();
    const card = document.querySelector('.connect-card') as HTMLElement;
    expect(card.textContent).toBe(c.invalid);
    expect(screen.queryByRole('button')).toBeNull();
    expect(redirectTo).not.toHaveBeenCalled();
  });

  it('sends a request the gateway refused back to the app at once', async () => {
    const refusal =
      'https://assistant.example/oauth/callback?error=invalid_request&error_description=code_challenge_method&state=af0ifjsldkj';
    replies['/api/connect/request'] = () => json({ redirect: refusal });
    openPage();

    await waitFor(() => expect(redirectTo).toHaveBeenCalledWith(refusal));
    expect(screen.getByRole('main')).toHaveAttribute('aria-busy', 'true');
    expect(screen.queryByRole('heading')).toBeNull();
  });

  it('follows no address but an http or https one', async () => {
    replies['/api/connect/request'] = () => json({ redirect: 'javascript:alert(1)' });
    openPage();

    expect(await screen.findByText(c.invalid)).toBeInTheDocument();
    expect(redirectTo).not.toHaveBeenCalled();
  });

  it('says a failure to ask the gateway in the app’s words, and asks again on Retry', async () => {
    replies['/api/connect/request'] = () => refuse(502, {});
    openPage();

    expect(await screen.findByText(strings.errors.generic)).toBeInTheDocument();
    replies['/api/connect/request'] = () => ready();
    await userEvent.setup().click(button(strings.common.retry));

    expect(await screen.findByRole('heading', { level: 1, name: c.title('Example Assistant') })).toBeInTheDocument();
    expect(requests()).toHaveLength(2);
  });

  it('allows, and leaves for the address with the code', async () => {
    openPage();
    await userEvent.setup().click(await screen.findByRole('button', { name: c.allow }));

    await waitFor(() => expect(redirectTo).toHaveBeenCalledWith(ALLOWED));
    expect(decisions().map((call) => [call.method, call.body])).toEqual([['POST', { request: 'ticket-1', allow: true }]]);
    expect(screen.getByRole('main')).toHaveAttribute('aria-busy', 'true');
  });

  it('cancels, and leaves for the address that says so', async () => {
    openPage();
    await userEvent.setup().click(await screen.findByRole('button', { name: c.cancel }));

    await waitFor(() => expect(redirectTo).toHaveBeenCalledWith(DENIED));
    expect(decisions().map((call) => call.body)).toEqual([{ request: 'ticket-1', allow: false }]);
  });

  it('holds both buttons while the answer is out, so one press is one decision', async () => {
    let answer: (response: Response) => void = () => {};
    replies['/api/connect/decision'] = () => new Promise<Response>((resolve) => (answer = resolve));
    const user = userEvent.setup();
    openPage();
    await user.click(await screen.findByRole('button', { name: c.allow }));

    expect(button(c.allow)).toBeDisabled();
    expect(button(c.cancel)).toBeDisabled();
    expect(button(c.otherAccount)).toBeDisabled();
    answer(json({ redirect: ALLOWED }));
    await waitFor(() => expect(redirectTo).toHaveBeenCalledTimes(1));
    expect(decisions()).toHaveLength(1);
  });

  it('says a ticket the gateway no longer honours is not valid', async () => {
    replies['/api/connect/decision'] = () => refuse(400);
    openPage();
    await userEvent.setup().click(await screen.findByRole('button', { name: c.allow }));

    expect(await screen.findByText(c.invalid)).toBeInTheDocument();
    expect(redirectTo).not.toHaveBeenCalled();
  });

  it('keeps the question after any other failure, says so, and gives the buttons back', async () => {
    replies['/api/connect/decision'] = () => refuse(500, {});
    openPage();
    await userEvent.setup().click(await screen.findByRole('button', { name: c.allow }));

    expect(await screen.findByRole('alert')).toHaveTextContent(strings.errors.generic);
    expect(button(c.allow)).toBeEnabled();
    expect(button(c.cancel)).toBeEnabled();
  });

  it('asks in 中文 when the interface is Chinese', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    replies['/api/connect/request'] = () => ready(UNVERIFIED);
    openPage();

    expect(await screen.findByRole('heading', { level: 1, name: '将 Example Helper 连接到随码？' })).toBeInTheDocument();
    for (const words of [
      'Example Helper（helper.example）请求使用你的随码账号 alice。',
      '随码无法核实这个应用由谁运营。只有当你是从信任的应用发起这次连接时，才继续。',
      '连接后，它可以：',
      '回答 Agent 的提问和审批请求，包括“总是允许”',
      '它发送的内容经由此网关发到你的电脑，由 Coding Agent 处理，再发送给该 Agent 所设置的 AI 服务。它从会话中读取的内容会发给 Example Helper。',
      '你允许之前，不会向 Agent 发送任何内容。你可以随时在“设置 › 已连接应用”中断开它。',
    ]) {
      expect(screen.getByText(words)).toBeInTheDocument();
    }
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual(['取消', '允许', '使用其他账号']);
  });
});

describe('/connect, signed out', () => {
  beforeEach(() => {
    signedIn = false;
  });

  it('signs in and comes back with the same query', async () => {
    const user = userEvent.setup();
    openApp(`/connect${QUERY}`);

    await waitFor(() => expect(address()).toBe('/login'));
    await user.type(screen.getByLabelText(strings.account.username), 'alice');
    await user.type(screen.getByLabelText(strings.account.password), 'devdevdev');
    await user.click(button(strings.login.submit));

    expect(await screen.findByRole('heading', { level: 1, name: c.title('Example Assistant') })).toBeInTheDocument();
    expect(address()).toBe(`/connect${QUERY}`);
  });

  it('takes a 401 from the request as signed out, whatever the first load said', async () => {
    signedIn = true;
    replies['/api/connect/request'] = () => refuse(401, { error: { code: 'unauthorized' } });
    openApp(`/connect${QUERY}`);

    await waitFor(() => expect(address()).toBe('/login'));
    expect(useAuth.getState().status).toBe('signed-out');
  });
});

describe('Use another account', () => {
  it('signs out and comes back to the same request as whoever signs in next', async () => {
    signedIn = true;
    const user = userEvent.setup();
    openApp(`/connect${QUERY}`);
    await user.click(await screen.findByRole('button', { name: c.otherAccount }));

    await waitFor(() => expect(address()).toBe('/login'));
    expect(calls.some((call) => call.path === '/api/logout' && call.method === 'POST')).toBe(true);
    await user.type(screen.getByLabelText(strings.account.username), 'carol');
    await user.type(screen.getByLabelText(strings.account.password), 'devdevdev');
    await user.click(button(strings.login.submit));

    await waitFor(() => expect(address()).toBe(`/connect${QUERY}`));
    expect(requests().map((call) => call.search)).toEqual([QUERY, QUERY]);
  });
});

/** jsdom lays nothing out, so the narrow-window and large-text rules are read from the stylesheet. */
describe('the card in a narrow window with large text', () => {
  const css = ['features/connect/connect.css', 'components/ui.css']
    .map((path) => readFileSync(join(process.cwd(), 'src', path), 'utf8'))
    .join('\n')
    .replace(/\/\*[\s\S]*?\*\//g, '');
  const rule = (selector: string): string => {
    const at = css.indexOf(`${selector} {`);
    expect(at, `${selector} has no rule`).toBeGreaterThan(-1);
    return css.slice(at, css.indexOf('}', at));
  };

  it('breaks a long name, host or account anywhere rather than widen the page', () => {
    expect(rule('.connect-card')).toMatch(/overflow-wrap: anywhere/);
    expect(rule('.page-card')).toMatch(/\swidth: 100%/);
    expect(rule('.page-card')).toMatch(/max-width: 460px/);
  });

  it('lets the buttons grow with their words and share a line only while both fit', () => {
    expect(rule('.connect-actions')).toMatch(/flex-wrap: wrap/);
    const buttons = rule('.connect-actions .btn');
    for (const declaration of [/white-space: normal/, /height: auto/, /min-height: 44px/, /max-width: 100%/]) {
      expect(buttons).toMatch(declaration);
    }
  });
});
