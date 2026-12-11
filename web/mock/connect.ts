/**
 * A71's connection page and Connected apps, mocked: the two apps an MCP client
 * could be — "Example Assistant", which publishes its client metadata on its
 * own site and so shows as verified, and "Example Helper", which registered
 * itself and shows as unverified — the request `/connect` reads, Allow and
 * Cancel, the account's connected apps, and the access tokens Settings
 * creates for assistants that take a key (Addendum 2). No OAuth server stands
 * behind it: Allow returns a made-up code and records the connection Settings
 * lists, and a token is a random value nothing checks.
 * Besides their own addresses, both apps return to `/api/mock-client/callback`
 * on the browser's loopback origin (any port, RFC 8252), where the mock shows
 * what the app would have received, so the whole flow runs offline.
 */
import { randomBytes, randomUUID } from 'node:crypto';

export const CALLBACK_PATH = '/api/mock-client/callback';

interface MockClient {
  client_id: string;
  name: string;
  host: string;
  verified: boolean;
  redirect_uris: string[];
}

const loopbackReturns = [`http://localhost${CALLBACK_PATH}`, `http://127.0.0.1${CALLBACK_PATH}`];

export const CLIENTS: MockClient[] = [
  {
    client_id: 'https://assistant.example/oauth/client.json',
    name: 'Example Assistant',
    host: 'assistant.example',
    verified: true,
    redirect_uris: ['https://assistant.example/oauth/callback', ...loopbackReturns],
  },
  {
    client_id: 'scd_example_helper',
    name: 'Example Helper',
    host: 'helper.example',
    verified: false,
    redirect_uris: ['https://helper.example/callback', ...loopbackReturns],
  },
];

interface Ticket {
  username: string;
  client: MockClient;
  redirect_uri: string;
  state: string | null;
  expires: number;
}

interface Grant {
  id: string;
  kind: 'oauth' | 'token';
  username: string;
  /** The app's `client_id`; null for an access token. */
  client_id: string | null;
  name: string;
  host: string | null;
  verified: boolean;
  created_at: number;
  last_used_at: number | null;
  expires_at: number | null;
}

/** What a route answers: the status and the JSON body. */
export interface Answer {
  status: number;
  body: unknown;
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** Addendum 2: a token lives 90 days, an account holds at most 10, and a name is 1 to 60 characters. */
const TOKEN_LIFETIME = 90 * DAY;
const MAX_TOKENS = 10;
const NAME_MAX = 60;
const LOOPBACK = new Set(['localhost', '127.0.0.1', '[::1]']);

const tickets = new Map<string, Ticket>();
const grants: Grant[] = [];

/**
 * The scripted owner starts with both apps, the assistant used today and the
 * helper never, and one access token, "Research assistant", used yesterday.
 */
export function seedConnections(owner: string): void {
  tickets.clear();
  grants.length = 0;
  const now = Date.now();
  const [assistant, helper] = CLIENTS as [MockClient, MockClient];
  grants.push(grantOf(owner, assistant, now - 12 * DAY, now - 2 * HOUR));
  grants.push(grantOf(owner, helper, now - 3 * DAY, null));
  grants.push(tokenGrant(owner, 'Research assistant', now - 5 * DAY, now - DAY));
}

function grantOf(username: string, client: MockClient, createdAt: number, lastUsedAt: number | null): Grant {
  const { client_id, name, host, verified } = client;
  return {
    id: randomUUID(),
    kind: 'oauth',
    username,
    client_id,
    name,
    host,
    verified,
    created_at: createdAt,
    last_used_at: lastUsedAt,
    expires_at: null,
  };
}

function tokenGrant(username: string, name: string, createdAt: number, lastUsedAt: number | null): Grant {
  return {
    id: randomUUID(),
    kind: 'token',
    username,
    client_id: null,
    name,
    host: null,
    verified: false,
    created_at: createdAt,
    last_used_at: lastUsedAt,
    expires_at: createdAt + TOKEN_LIFETIME,
  };
}

const live = (grant: Grant, now: number): boolean => grant.expires_at === null || grant.expires_at > now;

/** RFC 8252: a loopback `http` address matches with any port; every other one exactly. */
export function redirectMatches(registered: string, given: string): boolean {
  if (registered === given) return true;
  let want: URL;
  let got: URL;
  try {
    want = new URL(registered);
    got = new URL(given);
  } catch {
    return false;
  }
  if (want.protocol !== 'http:' || !LOOPBACK.has(want.hostname)) return false;
  return (
    got.protocol === 'http:' &&
    got.hostname === want.hostname &&
    got.pathname === want.pathname &&
    got.search === want.search
  );
}

const invalidRequest = (description: string): Answer => ({
  status: 400,
  body: { error: 'invalid_request', error_description: description },
});

/** The gateway's usual error envelope, which the Settings routes answer in. */
const envelope = (status: number, code: string, message: string): Answer => ({
  status,
  body: { ok: false, error: { code, message } },
});

/** The return address with the answer's parameters and the issuer on it. */
function back(redirect: string, params: Record<string, string | null>, origin: string): string {
  const url = new URL(redirect);
  for (const [key, value] of Object.entries(params)) if (value !== null) url.searchParams.set(key, value);
  url.searchParams.set('iss', origin);
  return url.toString();
}

/** What is wrong with a request whose return address is trusted, as `[error, description]`. */
function refusalOf(query: URLSearchParams, origin: string): [string, string] | null {
  if (query.get('response_type') !== 'code') return ['unsupported_response_type', 'response_type must be code'];
  if (!query.get('code_challenge')) return ['invalid_request', 'code_challenge is required'];
  if (query.get('code_challenge_method') !== 'S256') return ['invalid_request', 'code_challenge_method must be S256'];
  const scope = query.get('scope');
  if (scope !== null && scope !== 'sidecode') return ['invalid_scope', 'scope must be sidecode'];
  const resource = query.get('resource');
  if (resource !== null && resource !== `${origin}/mcp`) return ['invalid_target', 'resource must be this gateway'];
  return null;
}

/**
 * `GET /api/connect/request` for the signed-in `username`, named `account` on
 * the page. An unknown app or a return address it did not register is a 400,
 * never a redirect; anything else wrong goes back to the app.
 */
export function readRequest(query: URLSearchParams, username: string, account: string, origin: string): Answer {
  const client = CLIENTS.find((candidate) => candidate.client_id === query.get('client_id'));
  if (!client) return invalidRequest('unknown client_id');
  const redirect = query.get('redirect_uri') ?? '';
  if (!client.redirect_uris.some((registered) => redirectMatches(registered, redirect))) {
    return invalidRequest('redirect_uri is not one the client registered');
  }
  const state = query.get('state');
  const refusal = refusalOf(query, origin);
  if (refusal) {
    const [error, description] = refusal;
    return { status: 200, body: { redirect: back(redirect, { error, error_description: description, state }, origin) } };
  }
  const request = randomUUID();
  tickets.set(request, { username, client, redirect_uri: redirect, state, expires: Date.now() + 10 * MINUTE });
  const { name, host, verified } = client;
  return { status: 200, body: { request, client: { name, host, verified }, account } };
}

/** `POST /api/connect/decision`: Allow connects the app (replacing an earlier connection), Cancel refuses. */
export function decide(body: Record<string, unknown>, username: string, origin: string): Answer {
  const id = typeof body.request === 'string' ? body.request : '';
  const ticket = tickets.get(id);
  if (!ticket || ticket.username !== username || ticket.expires < Date.now()) {
    return invalidRequest('the request is unknown or has expired');
  }
  tickets.delete(id);
  const { client, redirect_uri: redirect, state } = ticket;
  if (body.allow !== true) {
    return { status: 200, body: { redirect: back(redirect, { error: 'access_denied', state }, origin) } };
  }
  forgetGrant(username, client.client_id);
  grants.push(grantOf(username, client, Date.now(), null));
  const code = randomBytes(24).toString('base64url');
  return { status: 200, body: { redirect: back(redirect, { code, state }, origin) } };
}

function forgetGrant(username: string, clientId: string): void {
  const index = grants.findIndex((grant) => grant.username === username && grant.client_id === clientId);
  if (index >= 0) grants.splice(index, 1);
}

/** `GET /api/connected-apps`: the account's live connections and tokens, newest first. */
export function appsOf(username: string): Omit<Grant, 'username' | 'client_id'>[] {
  const now = Date.now();
  return grants
    .filter((grant) => grant.username === username && live(grant, now))
    .sort((a, b) => b.created_at - a.created_at)
    .map(({ id, kind, name, host, verified, created_at, last_used_at, expires_at }) => ({
      id,
      kind,
      name,
      host,
      verified,
      created_at,
      last_used_at,
      expires_at,
    }));
}

/**
 * `POST /api/connected-apps/tokens`: a new access token, handed out this once
 * (`sco_pat_` and 256 random bits), or the refusal of a name outside 1 to 60
 * characters or of an eleventh live token.
 */
export function createToken(username: string, body: Record<string, unknown>): Answer {
  const name = typeof body.name === 'string' ? body.name.trim() : '';
  if (name.length === 0 || [...name].length > NAME_MAX) {
    return envelope(400, 'bad_request', 'The name must be 1 to 60 characters.');
  }
  const now = Date.now();
  const held = grants.filter((grant) => grant.username === username && grant.kind === 'token' && live(grant, now));
  if (held.length >= MAX_TOKENS) return envelope(409, 'conflict', 'You can have at most 10 access tokens.');
  const grant = tokenGrant(username, name, now, null);
  grants.push(grant);
  const token = `sco_pat_${randomBytes(32).toString('base64url')}`;
  return {
    status: 201,
    body: { id: grant.id, name, token, expires_at: grant.expires_at, created_at: grant.created_at },
  };
}

/** `DELETE /api/connected-apps/{id}`: whether the account had it. */
export function disconnect(username: string, id: string): boolean {
  const index = grants.findIndex((grant) => grant.id === id && grant.username === username);
  if (index < 0) return false;
  grants.splice(index, 1);
  return true;
}

/** A deleted account's connections and open requests. */
export function forgetConnections(username: string): void {
  for (let i = grants.length - 1; i >= 0; i -= 1) if (grants[i]?.username === username) grants.splice(i, 1);
  for (const [id, ticket] of tickets) if (ticket.username === username) tickets.delete(id);
}

const escapeHtml = (text: string): string =>
  text.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c);

/** The mock app's own page at the return address: every parameter it received. */
export function callbackPage(query: URLSearchParams): string {
  const rows = [...query]
    .map(([key, value]) => `<tr><th>${escapeHtml(key)}</th><td>${escapeHtml(value)}</td></tr>`)
    .join('');
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mock app</title>
<style>
body { margin: 0; padding: 32px 16px; font: 15px/1.5 -apple-system, system-ui, sans-serif; background: #f5f5f4; color: #111; }
main { max-width: 560px; margin: 0 auto; }
table { width: 100%; border-collapse: collapse; background: #fff; border-radius: 12px; }
th, td { padding: 8px 12px; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
th { width: 30%; color: #6b6b6b; font-weight: 500; }
</style>
</head>
<body>
<main>
<h1>Mock app: what it received</h1>
<table>${rows}</table>
<p><a href="/settings/connected-apps">Back to SideCode</a></p>
</main>
</body>
</html>
`;
}
