/**
 * An open microphone is on show, and can be closed, on every page: the pages that have an entry to
 * the voice assistant show the call there, and all the others show it in the corner. Through the
 * real `App` and its own routes, so a page added to them with no entry has the corner's too.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { Link, MemoryRouter } from 'react-router';
import { App } from '../../src/App';
import { CONNECT_PATH } from '../../src/features/connect/connectPath';
import { liveTables } from '../../src/features/live/strings';
import { useAuth } from '../../src/stores/auth';
import { useConnection } from '../../src/stores/connection';
import { useDevices } from '../../src/stores/devices';
import { keyOf, useSessions } from '../../src/stores/sessions';
import { useSettings } from '../../src/stores/settings';
import { strings } from '../../src/strings';
import { devices, sessions } from '../../mock/fixtures';
import { json } from '../json';
import { type FakeWebSocket, READY } from './audioFakes';
import { afterLive, available, beforeLive, context, dial, en, endCall } from './harness';

const NEW_SESSION = '/sessions/new';
const conversation = { ...sessions[0]!, turn: null, usage: null };
const draft = { id: 'd1', session: 'Billing', text: 'Skip the migration tests' };
const connect = useConnection.getState().connect;

/** A gateway with the assistant on offer. */
function answer(path: string): Response {
  if (path === '/api/live/status') return json(available);
  if (path === '/api/config') {
    return json({ stt: { enabled: false }, push: { web_enabled: false, apns_enabled: false } });
  }
  if (path === '/api/session') {
    return json({ ok: true, user: { username: 'admin', role: 'admin' }, exp: 0 });
  }
  return json({});
}

const pathOf = (input: RequestInfo | URL): string =>
  new URL(String(input), 'http://gateway.test').pathname;

// jsdom scrolls nothing, and a conversation scrolls itself to its last row.
const nativeScrollTo = HTMLElement.prototype.scrollTo;
beforeAll(() => {
  HTMLElement.prototype.scrollTo = (() => undefined) as HTMLElement['scrollTo'];
});
afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

beforeEach(() => {
  beforeLive();
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => answer(pathOf(input))));
  // The app's own socket is not what is under test: it would only be one more fake in the list.
  useConnection.setState({ connect: vi.fn() });
  useAuth.setState({ status: 'signed-in', username: 'admin', role: 'admin' });
  useDevices.setState({ devices: [...devices], loaded: true });
  useSessions.setState({ sessions: { [keyOf(conversation)]: conversation }, loaded: true });
});

afterEach(() => {
  afterLive();
  useConnection.setState({ connect });
  useAuth.setState({ status: 'unknown', username: null, role: null });
});

const shown = (): HTMLElement[] => screen.queryAllByRole('button', { name: en.openInCall });
const panel = (): HTMLElement | null => screen.queryByRole('dialog', { name: en.title });
const corner = (): Element | null => document.querySelector('.call-corner');
const press = (name: string): void => void fireEvent.click(screen.getByRole('button', { name }));
/** The panel's own button: a page has a Close and a Send of other things. */
const pressIn = (name: string): void =>
  void fireEvent.click(within(panel()!).getByRole('button', { name }));

/** Opens the app on `at`, beside a link that leads to `to`. */
function openApp(at: string, to: string): void {
  render(
    <MemoryRouter initialEntries={[at]}>
      <App />
      <Link to={to}>elsewhere</Link>
    </MemoryRouter>,
  );
}

/** Follows the link, until the page it leads to has arrived: some are fetched as they open. */
async function goThere(): Promise<void> {
  fireEvent.click(screen.getByRole('link', { name: 'elsewhere' }));
  await waitFor(() => expect(document.querySelector('.boot')).toBeNull());
}

/** A call started on Sessions, with its panel closed again. */
async function inACall(to: string): Promise<FakeWebSocket> {
  openApp('/sessions', to);
  fireEvent.click(await screen.findByRole('button', { name: en.open }));
  const ws = await dial();
  ws.open();
  act(() => ws.serverSend(READY));
  await screen.findByRole('button', { name: en.hangUp });
  await waitFor(() => expect(context().worklets).toHaveLength(1));
  pressIn(en.close);
  return ws;
}

/** The new-session page, with the call that was started on the page before it. */
async function onNewSession(): Promise<FakeWebSocket> {
  const ws = await inACall(NEW_SESSION);
  await goThere();
  return ws;
}

describe('a page with no entry of its own', () => {
  it.each([
    NEW_SESSION,
    `${CONNECT_PATH}?client_id=an-app`,
    `/sessions/${conversation.device_id}/not-there`,
  ])('shows a call that is on, and can end it: %s', async (path) => {
    const ws = await inACall(path);
    await goThere();

    expect(shown()).toHaveLength(1);
    expect(corner()).toContainElement(shown()[0]!);
    expect(corner()).toHaveClass('glass');

    press(en.openInCall);
    expect(within(panel()!).getByRole('button', { name: en.mute })).toBeEnabled();
    pressIn(en.hangUp);
    expect(ws.commands().at(-1)).toEqual({ type: 'hangup' });
    endCall(ws, 'hangup');
    expect(context().closed).toBe(true);
    expect(corner()).toBeNull();
  });
});

describe('a page with an entry of its own', () => {
  it.each(['/devices', '/settings', `/sessions/${keyOf(conversation)}`])(
    'shows the call there, and once: %s',
    async (path) => {
      await inACall(path);
      await goThere();

      expect(shown()).toHaveLength(1);
      expect(shown()[0]!.closest('header')).not.toBeNull();
      expect(corner()).toBeNull();
    },
  );
});

describe('the new-session page', () => {
  it('shows nothing of the assistant with no call on, and asks the gateway nothing about it', async () => {
    openApp(NEW_SESSION, '/sessions');
    await screen.findByRole('heading', { level: 1, name: strings.start.title });
    await act(async () => undefined);

    expect(corner()).toBeNull();
    expect(screen.queryByRole('button', { name: en.open })).toBeNull();
    expect(vi.mocked(fetch).mock.calls.map(([input]) => pathOf(input as string))).not.toContain(
      '/api/live/status',
    );
  });

  it('shows what was said so far, and gives focus back to the button', async () => {
    const ws = await onNewSession();
    act(() => ws.serverSend({ type: 'caption', speaker: 'user', delta: 'What is running?' }));

    press(en.openInCall);
    expect(within(panel()!).getByText('What is running?')).toBeInTheDocument();
    expect(panel()).toHaveFocus();
    fireEvent.keyDown(panel()!, { key: 'Escape' });

    expect(panel()).toBeNull();
    expect(shown()[0]).toHaveFocus();
  });

  it('brings a draft up, and sends it on Send', async () => {
    const ws = await onNewSession();
    act(() => ws.serverSend({ type: 'draft', draft }));

    expect(within(panel()!).getByText(draft.text)).toBeInTheDocument();
    pressIn(en.send);
    expect(ws.commands().at(-1)).toEqual({ type: 'draft.send', draft_id: 'd1' });
  });

  it('shows a draft that was waiting when the person came', async () => {
    const ws = await inACall(NEW_SESSION);
    act(() => ws.serverSend({ type: 'draft', draft }));
    pressIn(en.close);
    await goThere();

    expect(within(panel()!).getByText(draft.text)).toBeInTheDocument();
  });

  it('says why the account ended a call, until the person closes that', async () => {
    const ws = await onNewSession();
    endCall(ws, 'quota_exceeded');

    expect(within(panel()!).getByText(en.paused)).toBeInTheDocument();
    expect(corner()).toBeNull();
    pressIn(en.close);
    expect(panel()).toBeNull();
  });

  it('speaks the language of the interface', async () => {
    await onNewSession();
    act(() => useSettings.setState({ language: 'zh-Hans' }));

    expect(corner()).toContainElement(
      screen.getByRole('button', { name: liveTables['zh-Hans'].openInCall }),
    );
  });

  it('hands the call on to the page that has an entry, with one button all along', async () => {
    const ws = await onNewSession();
    fireEvent.click(screen.getByRole('button', { name: strings.nav.backToSessions }));
    await screen.findByRole('heading', { name: strings.sessions.title });

    expect(shown()).toHaveLength(1);
    expect(corner()).toBeNull();
    expect(ws.closedWith).toBeNull();
  });
});
