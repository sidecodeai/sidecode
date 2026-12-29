/**
 * One browser, one cookie, two people. A tab left open while another one signed the first person
 * out and the second in dials again over the second's cookie, and `hello` names somebody else than
 * the tab was signed in as. Everything of the first person's goes, as on signing out, and the tab
 * becomes the second's, who stays signed in. Through the real `App`, over a gateway of this file's.
 */
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../src/App';
import type { HelloFrame } from '../src/protocol/frames';
import { useAuth } from '../src/stores/auth';
import { useDrafts } from '../src/stores/drafts';
import { readSettingsFor, useSettings } from '../src/stores/settings';
import { signOut } from '../src/stores/signOut';
import { rememberTerminal, rememberedTerminal } from '../src/stores/terminal';
import { devices, sessions } from '../mock/fixtures';
import { Address } from './Address';
import { json } from './json';
import { SpeechSocket } from './speechGateway';
import { address, computer, field } from './startPage';

const alice = { username: 'alice', device: devices[0]! };
const bob = { username: 'bob', device: devices[1]! };
type Person = typeof alice;

const WORDS = 'the words nobody else may see';

const hello = ({ username, device }: Person): HelloFrame => ({
  type: 'hello',
  protocol: 1,
  gateway_version: '1.24.2',
  user: { username, role: 'member' },
  devices: [device],
  sessions: sessions.filter(({ device_id }) => device_id === device.device_id),
  stt: { enabled: false, languages: ['auto'] },
  preferences: { resume_after_limit: false },
  server_time: Date.now(),
});

/** Whoever signed in last in this browser, in whichever tab. */
let cookie: Person;
let dialled: SpeechSocket[];
/** Every HTTP request, as `GET /api/session`, and what the settings sent up held. */
let requests: string[];
let settingsSent: Record<string, unknown>[];

async function answer(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const { pathname } = new URL(String(input), 'http://gateway.test');
  requests.push(`${init?.method ?? 'GET'} ${pathname}`);
  if (pathname === '/api/live/status') return json({}, 404);
  if (pathname === '/api/session') {
    return json({ ok: true, user: { username: cookie.username, role: 'member' }, exp: 0 });
  }
  if (pathname === '/api/preferences') {
    const changes = JSON.parse(String(init?.body)) as Record<string, unknown>;
    settingsSent.push(changes);
    return json({ preferences: { resume_after_limit: false, ...changes } });
  }
  return json({});
}

// jsdom scrolls nothing, and a conversation scrolls itself to its last row.
const nativeScrollTo = HTMLElement.prototype.scrollTo;
beforeAll(() => {
  HTMLElement.prototype.scrollTo = (() => undefined) as HTMLElement['scrollTo'];
});
afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

beforeEach(() => {
  dialled = [];
  requests = [];
  settingsSent = [];
  vi.stubGlobal('fetch', vi.fn(answer));
  vi.stubGlobal(
    'WebSocket',
    class extends SpeechSocket {
      constructor(url: string) {
        super(url);
        dialled.push(this);
      }
    },
  );
  useAuth.setState({ status: 'unknown', username: null, role: null });
  useSettings.setState({ language: 'en', timelineDetail: 'simple' });
});

afterEach(() => {
  cleanup();
  signOut();
  vi.unstubAllGlobals();
  useAuth.setState({ status: 'unknown', username: null, role: null });
  readSettingsFor(null);
});

/** The app dials for the `nth` time, and the gateway answers for whoever the cookie names. */
async function connected(nth: number): Promise<void> {
  await waitFor(() => expect(dialled).toHaveLength(nth));
  await act(async () => dialled[nth - 1]!.deliver({ ...hello(cookie) }));
}

/** A tab of this person's, open at `at`. */
async function tabOf(person: Person, at: string): Promise<void> {
  cookie = person;
  render(
    <MemoryRouter initialEntries={[at]}>
      <App />
      <Address />
    </MemoryRouter>,
  );
  await connected(1);
}

/** Another tab signs `person` in, this one loses its connection, and it dials again. */
async function backAs(person: Person): Promise<void> {
  cookie = person;
  settingsSent = [];
  act(() => dialled[0]!.onclose?.({ code: 1006 }));
  await connected(2);
}

describe('a tab whose browser is signed in as somebody else', () => {
  it('is emptied and becomes theirs, who stay signed in', async () => {
    await tabOf(alice, '/sessions/new');
    await userEvent.setup().type(field(), WORDS);
    rememberTerminal(alice.device.device_id, 'term-a');
    await backAs(bob);
    await connected(3);

    expect(useAuth.getState()).toMatchObject({ status: 'signed-in', username: 'bob' });
    expect(field()).toHaveValue('');
    expect(computer()).toHaveTextContent(bob.device.name);
    expect(useDrafts.getState().drafts).toEqual({});
    expect(rememberedTerminal(alice.device.device_id)).toBeNull();
    expect(JSON.stringify(dialled.map(({ sent }) => sent))).not.toContain(WORDS);
    expect(requests).not.toContain('POST /api/logout');
    // The connection that told of it is let go: the tab starts over as the second person's.
    expect(dialled[1]!.readyState).toBe(3);
  });

  // A41: a `hello` writes up what the account has not chosen yet from what the tab holds.
  it("puts none of the first person's settings into the second one's account", async () => {
    await tabOf(alice, '/sessions');
    act(() => useSettings.setState({ timelineDetail: 'detailed' }));
    await backAs(bob);
    await connected(3);

    await waitFor(() => expect(settingsSent).toHaveLength(1));
    expect(settingsSent[0]).toMatchObject({ timeline_detail: 'simple' });
  });

  it.each([
    `/sessions/${alice.device.device_id}/ses-flaky`,
    `/devices/${alice.device.device_id}`,
    // Opening one of these adds the computer it is from to whoever is signed in.
    '/pair#a-token-of-alice',
  ])("leaves the page of something of the first person's: %s", async (at) => {
    await tabOf(alice, at);
    expect(address()).toBe(at);
    await backAs(bob);
    await connected(3);

    await waitFor(() => expect(address()).toBe('/sessions'));
    expect(document.body).not.toHaveTextContent(alice.device.name);
    expect(document.body).not.toHaveTextContent('Fix flaky auth test');
    const claims = requests.filter((request) => request.endsWith('/claim'));
    expect(claims).toHaveLength(at.startsWith('/pair') ? 1 : 0);
  });

  it('learns it as well when it asks the gateway who is signed in', async () => {
    await tabOf(alice, '/sessions/new');
    await userEvent.setup().type(field(), WORDS);
    cookie = bob;
    await act(async () => useAuth.getState().check());
    await connected(2);

    expect(useAuth.getState()).toMatchObject({ status: 'signed-in', username: 'bob' });
    expect(field()).toHaveValue('');
    expect(useDrafts.getState().drafts).toEqual({});
  });
});

describe('a tab of the same person', () => {
  it('keeps everything when it comes back', async () => {
    await tabOf(alice, '/sessions/new');
    await userEvent.setup().type(field(), WORDS);
    await backAs(alice);

    expect(field()).toHaveValue(WORDS);
    expect(screen.queryByText(bob.device.name)).toBeNull();
    expect(useDrafts.getState().drafts).not.toEqual({});
    expect(requests.filter((request) => request === 'GET /api/session')).toHaveLength(1);
    expect(dialled).toHaveLength(2);
  });
});
