/**
 * The mock gateway's A71 routes (`mock/connect.ts`), which offline runs of the
 * web app drive: an unknown app or a return address it did not register is a
 * 400 and never a redirect, a loopback return matches on any
 * port, anything else wrong goes back to the app, Allow connects (replacing an
 * earlier connection) and Cancel refuses, a ticket is the account's and is
 * used once, Connected apps lists and disconnects per account, and an access
 * token is made once, named, for 90 days, ten at most (Addendum 2).
 */
import { beforeEach, describe, expect, it } from 'vitest';
import {
  CALLBACK_PATH,
  CLIENTS,
  appsOf,
  callbackPage,
  createToken,
  decide,
  disconnect,
  forgetConnections,
  readRequest,
  redirectMatches,
  seedConnections,
} from '../mock/connect';

const ORIGIN = 'http://localhost:5173';
const [ASSISTANT, HELPER] = CLIENTS as [(typeof CLIENTS)[number], (typeof CLIENTS)[number]];

function query(over: Record<string, string | null> = {}): URLSearchParams {
  const params: Record<string, string | null> = {
    response_type: 'code',
    client_id: ASSISTANT.client_id,
    redirect_uri: `${ORIGIN}${CALLBACK_PATH}`,
    code_challenge: 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
    code_challenge_method: 'S256',
    state: 'xyz',
    scope: 'sidecode',
    ...over,
  };
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value !== null) search.set(key, value);
  return search;
}

const ticketOf = (answer: { body: unknown }): string => (answer.body as { request: string }).request;
const redirectOf = (answer: { body: unknown }): URL => new URL((answer.body as { redirect: string }).redirect);

beforeEach(() => seedConnections('admin'));

describe('the mock connection request', () => {
  it('names a verified app and an unverified one, with the account', () => {
    const verified = readRequest(query(), 'admin', 'admin', ORIGIN);
    expect(verified.status).toBe(200);
    expect(verified.body).toMatchObject({
      client: { name: 'Example Assistant', host: 'assistant.example', verified: true },
      account: 'admin',
    });
    const unverified = readRequest(query({ client_id: HELPER.client_id }), 'alice', 'alice@example.com', ORIGIN);
    expect(unverified.body).toMatchObject({
      client: { name: 'Example Helper', host: 'helper.example', verified: false },
      account: 'alice@example.com',
    });
  });

  it('refuses an unknown app or a return address it did not register with a 400, never a redirect', () => {
    const refused: Record<string, string>[] = [
      { client_id: 'https://unknown.example/client.json' },
      { redirect_uri: 'https://evil.example/callback' },
      { redirect_uri: `https://localhost${CALLBACK_PATH}` },
    ];
    for (const over of refused) {
      const answer = readRequest(query(over), 'admin', 'admin', ORIGIN);
      expect(answer.status).toBe(400);
      expect(answer.body).toMatchObject({ error: 'invalid_request' });
    }
  });

  it('matches a loopback return on any port, and every other one exactly', () => {
    expect(redirectMatches(`http://localhost${CALLBACK_PATH}`, `http://localhost:5173${CALLBACK_PATH}`)).toBe(true);
    expect(redirectMatches(`http://127.0.0.1${CALLBACK_PATH}`, `http://127.0.0.1:33418${CALLBACK_PATH}`)).toBe(true);
    expect(redirectMatches(`http://localhost${CALLBACK_PATH}`, `http://localhost:5173/elsewhere`)).toBe(false);
    expect(redirectMatches('https://assistant.example/oauth/callback', 'https://assistant.example:8443/oauth/callback')).toBe(
      false,
    );
  });

  it.each([
    [{ response_type: 'token' }, 'unsupported_response_type'],
    [{ code_challenge: null }, 'invalid_request'],
    [{ code_challenge_method: 'plain' }, 'invalid_request'],
    [{ scope: 'everything' }, 'invalid_scope'],
    [{ resource: 'https://elsewhere.example/mcp' }, 'invalid_target'],
  ])('sends %o back to the app as %s, with the state and the issuer', (over, error) => {
    const answer = readRequest(query(over), 'admin', 'admin', ORIGIN);
    expect(answer.status).toBe(200);
    const back = redirectOf(answer);
    expect(back.pathname).toBe(CALLBACK_PATH);
    expect(back.searchParams.get('error')).toBe(error);
    expect(back.searchParams.get('state')).toBe('xyz');
    expect(back.searchParams.get('iss')).toBe(ORIGIN);
  });

  it('takes the gateway’s own resource', () => {
    expect(readRequest(query({ resource: `${ORIGIN}/mcp` }), 'admin', 'admin', ORIGIN).body).toHaveProperty('request');
  });
});

describe('the mock decision', () => {
  it('connects on Allow, replacing an earlier connection, and returns a code with the state', () => {
    const before = appsOf('admin').filter((app) => app.name === 'Example Assistant');
    const answer = decide({ request: ticketOf(readRequest(query(), 'admin', 'admin', ORIGIN)), allow: true }, 'admin', ORIGIN);

    const back = redirectOf(answer);
    expect(back.searchParams.get('code')).toMatch(/^[\w-]{20,}$/);
    expect(back.searchParams.get('state')).toBe('xyz');
    const after = appsOf('admin').filter((app) => app.name === 'Example Assistant');
    expect(after).toHaveLength(1);
    expect(after[0]?.id).not.toBe(before[0]?.id);
    expect(after[0]?.last_used_at).toBeNull();
  });

  it('refuses on Cancel and connects nothing', () => {
    const answer = decide(
      { request: ticketOf(readRequest(query(), 'alice', 'alice', ORIGIN)), allow: false },
      'alice',
      ORIGIN,
    );
    expect(redirectOf(answer).searchParams.get('error')).toBe('access_denied');
    expect(appsOf('alice')).toEqual([]);
  });

  it('honours a ticket once, and only for its own account', () => {
    const ticket = ticketOf(readRequest(query(), 'alice', 'alice', ORIGIN));
    expect(decide({ request: ticket, allow: true }, 'admin', ORIGIN).status).toBe(400);
    expect(decide({ request: ticket, allow: true }, 'alice', ORIGIN).status).toBe(200);
    expect(decide({ request: ticket, allow: true }, 'alice', ORIGIN).status).toBe(400);
  });
});

describe('the mock connected apps', () => {
  it('start with the scripted owner’s two apps and one token, newest first, and none for anyone else', () => {
    expect(appsOf('admin').map((app) => [app.kind, app.name, app.host, app.verified, app.last_used_at === null])).toEqual([
      ['oauth', 'Example Helper', 'helper.example', false, true],
      ['token', 'Research assistant', null, false, false],
      ['oauth', 'Example Assistant', 'assistant.example', true, false],
    ]);
    const [helper, token] = appsOf('admin');
    expect(helper?.expires_at).toBeNull();
    expect((token?.expires_at ?? 0) - (token?.created_at ?? 0)).toBe(90 * 24 * 60 * 60_000);
    expect(appsOf('alice')).toEqual([]);
  });

  it('disconnect one of the account’s own, and no one else’s', () => {
    const [helper] = appsOf('admin');
    expect(disconnect('alice', helper?.id ?? '')).toBe(false);
    expect(disconnect('admin', helper?.id ?? '')).toBe(true);
    expect(appsOf('admin')).toHaveLength(2);
  });

  it('go with the account', () => {
    forgetConnections('admin');
    expect(appsOf('admin')).toEqual([]);
  });
});

describe('the mock access tokens', () => {
  it('hand a new token out once, named, with when it expires, and list it with no host', () => {
    const answer = createToken('alice', { name: '  Muse  ' });
    expect(answer.status).toBe(201);
    const body = answer.body as { id: string; name: string; token: string; expires_at: number; created_at: number };
    expect(body.name).toBe('Muse');
    expect(body.token).toMatch(/^sco_pat_[\w-]{43}$/);
    expect(body.expires_at - body.created_at).toBe(90 * 24 * 60 * 60_000);
    expect(appsOf('alice')).toEqual([
      {
        id: body.id,
        kind: 'token',
        name: 'Muse',
        host: null,
        verified: false,
        created_at: body.created_at,
        last_used_at: null,
        expires_at: body.expires_at,
      },
    ]);
    expect(JSON.stringify(appsOf('alice'))).not.toContain(body.token);
  });

  it('refuse a name outside 1 to 60 characters in the gateway’s usual envelope', () => {
    for (const name of ['', '   ', 'x'.repeat(61), 42]) {
      const answer = createToken('alice', { name });
      expect(answer.status).toBe(400);
      expect(answer.body).toMatchObject({ ok: false, error: { code: 'bad_request' } });
    }
    expect(createToken('alice', { name: 'x'.repeat(60) }).status).toBe(201);
  });

  it('refuse an eleventh live token with the gateway’s sentence', () => {
    for (let i = 0; i < 10; i += 1) expect(createToken('alice', { name: `Key ${i}` }).status).toBe(201);
    expect(createToken('alice', { name: 'One more' })).toEqual({
      status: 409,
      body: { ok: false, error: { code: 'conflict', message: 'You can have at most 10 access tokens.' } },
    });
  });

  it('disconnect like any connected app', () => {
    const { id } = createToken('alice', { name: 'Muse' }).body as { id: string };
    expect(disconnect('alice', id)).toBe(true);
    expect(appsOf('alice')).toEqual([]);
  });
});

describe('the mock app’s return page', () => {
  it('shows every parameter it received, escaped', () => {
    const page = callbackPage(new URLSearchParams({ code: 'abc', state: '<script>' }));
    expect(page).toContain('<th>code</th><td>abc</td>');
    expect(page).toContain('&lt;script&gt;');
    expect(page).not.toContain('<script>');
  });
});
