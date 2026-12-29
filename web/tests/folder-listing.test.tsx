/**
 * The folder dialog reads one folder at a time off the computer (`useFolderListing.ts`). One it could
 * not read is said in a sentence of the app's: with nothing on screen yet, under the folder it was to
 * begin with and with Retry beside it; with a list on screen, over that list, which stays. What only a
 * missing connection stands in the way of is read as soon as there is one. Where the computer refuses
 * the folder it was to begin with, Retry alone would lead nowhere, so its home folder can be opened.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DirectoryPicker } from '../src/features/sessions/DirectoryPicker';
import { rpc } from '../src/lib/gateway';
import { noConnection, RequestError, type SocketStatus } from '../src/lib/ws';
import type { DirsResult } from '../src/protocol/frames';
import { useConnection } from '../src/stores/connection';
import { strings } from '../src/strings';

vi.mock('../src/lib/gateway', () => ({
  rpc: vi.fn(),
  getSocket: () => null,
  setSocket: () => undefined,
}));

const listing = (path: string, parent: string | null, ...names: string[]): DirsResult => ({
  path,
  parent,
  entries: names.map((name) => ({ name, path: `${path}/${name}`, is_git: false })),
  recent: [],
});

const HOME = listing('/Users/me', '/Users', 'dev');
const DEV = listing('/Users/me/dev', '/Users/me', 'gateway', 'web');
const WEB = listing('/Users/me/dev/web', '/Users/me/dev');
const GATEWAY = listing('/Users/me/dev/gateway', '/Users/me/dev');

/** What the computer has to say of a folder. Asked for none in particular, it is its home. */
type Folders = (path: string | undefined) => DirsResult | Promise<DirsResult>;

const readable: Folders = (path) =>
  [DEV, WEB, GATEWAY].find((folder) => folder.path === path) ?? HOME;

/** An answer that comes when the test says so. */
function later() {
  let give!: (folder: DirsResult) => void;
  let fail!: (reason: RequestError) => void;
  const answer = new Promise<DirsResult>((resolve, reject) => {
    give = resolve;
    fail = reject;
  });
  return { answer, give, fail };
}

/** Answers for the computer, as long as there is a connection to ask it over. */
function serving(folders: Folders): void {
  vi.mocked(rpc).mockImplementation((async (_type: string, params: { path?: string }) => {
    if (useConnection.getState().status !== 'open') throw noConnection();
    return folders(params.path);
  }) as unknown as typeof rpc);
}

const refusing = (code: string, message = ''): never => {
  throw new RequestError({ code, message });
};

const connection = (status: SocketStatus): void => act(() => useConnection.setState({ status }));

/** Lets whatever has been answered by now reach the page. */
const settled = (): Promise<void> => act(async () => undefined);

const dialog = (startPath?: string) => (
  <DirectoryPicker open deviceId="dev-mac" startPath={startPath} onClose={vi.fn()} onPick={vi.fn()} />
);

/** The path the dialog shows, whole. */
const path = (): string => document.querySelector('.picker-path')?.textContent ?? '';
const standsIn = (folder: string): Promise<void> => waitFor(() => expect(path()).toBe(folder));
const row = (name: string): HTMLElement => screen.getByRole('button', { name });
const retry = (): HTMLElement | null => screen.queryByRole('button', { name: strings.common.retry });
const home = (): HTMLElement | null => screen.queryByRole('button', { name: 'Open home folder' });
const says = (sentence: string): boolean => screen.queryByText(sentence) !== null;

const forbidden = (name: string): string =>
  `SideCode is not allowed to read “${name}”. Allow it on the computer, then try again.`;
const missing = (name: string): string => `“${name}” is no longer there.`;

beforeEach(() => {
  vi.mocked(rpc).mockReset();
  useConnection.setState({ status: 'open' });
});

describe('a folder to begin with that could not be read', () => {
  it('is named, over the reason and Retry, which reads it again', async () => {
    let online = false;
    serving((at) => (online ? readable(at) : refusing('device_offline', 'device is offline')));
    render(dialog(DEV.path));

    expect(await screen.findByText(strings.errors.deviceOffline)).toBeInTheDocument();
    expect(path()).toBe('~/dev');
    expect(says(strings.common.loading)).toBe(false);

    online = true;
    await userEvent.click(retry()!);
    expect(await screen.findByRole('button', { name: 'gateway' })).toBeInTheDocument();
    expect(path()).toBe('~/dev');
    expect(says(strings.errors.deviceOffline)).toBe(false);
    expect(retry()).toBeNull();
  });

  it.each(['device_offline', 'timeout', 'internal'])(
    'has only Retry where the computer would read no other folder either: %s',
    async (code) => {
      serving(() => refusing(code));
      render(dialog(DEV.path));

      await waitFor(() => expect(retry()).toBeInTheDocument());
      expect(home()).toBeNull();
    },
  );

  it('is home, by the name every shell has for it, where the page names none', async () => {
    serving(() => refusing('timeout'));
    render(dialog());

    expect(await screen.findByText(strings.errors.timeout)).toBeInTheDocument();
    expect(path()).toBe('~');
    expect(retry()).toBeInTheDocument();
  });

  it('is read by itself once there is a connection', async () => {
    serving(readable);
    connection('reconnecting');
    render(dialog(DEV.path));

    expect(await screen.findByText(strings.errors.disconnected)).toBeInTheDocument();
    expect(path()).toBe('~/dev');
    expect(home()).toBeNull();

    connection('open');
    expect(says(strings.errors.disconnected)).toBe(false);
    expect(await screen.findByRole('button', { name: 'gateway' })).toBeInTheDocument();
  });

  it('is read again when the connection went before the answer came', async () => {
    const { answer, fail } = later();
    serving(() => answer);
    render(dialog(DEV.path));
    expect(path()).toBe(strings.common.loading);

    // As the socket has it: what it was still waiting for fails, and then it says that it has gone.
    act(() => {
      fail(new RequestError({ code: 'internal', message: '' }));
      useConnection.setState({ status: 'reconnecting' });
    });
    expect(await screen.findByText(strings.errors.disconnected)).toBeInTheDocument();
    expect(path()).toBe('~/dev');

    serving(readable);
    connection('open');
    expect(await screen.findByRole('button', { name: 'gateway' })).toBeInTheDocument();
    expect(says(strings.errors.disconnected)).toBe(false);
  });

  it('gives way to the home folder when the page learns that it is not there', async () => {
    serving((at) => (at === undefined ? HOME : refusing('not_found', 'not a directory: /Users/me/gone')));
    const { rerender } = render(dialog('/Users/me/gone'));
    expect(await screen.findByText(missing('gone'))).toBeInTheDocument();

    rerender(dialog());
    expect(await screen.findByRole('button', { name: 'dev' })).toBeInTheDocument();
    expect(says(missing('gone'))).toBe(false);
  });
});

describe('a folder to begin with that the computer refuses', () => {
  it.each([
    ['forbidden', forbidden('dev')],
    ['not_found', missing('dev')],
  ])('is named, with its home folder to open beside Retry: %s', async (code, sentence) => {
    serving((at) => (at === undefined ? HOME : refusing(code, `cannot read ${at}`)));
    render(dialog(DEV.path));

    expect(await screen.findByText(sentence)).toBeInTheDocument();
    expect(path()).toBe('~/dev');
    expect(retry()!.nextElementSibling).toBe(home());

    await userEvent.click(home()!);
    expect(await screen.findByRole('button', { name: 'dev' })).toBeInTheDocument();
    expect(path()).toBe('~');
    expect(says(sentence)).toBe(false);
    expect(home()).toBeNull();
  });

  it.each([undefined, '~', '/Users/me'])(
    'may be home itself, and then there is none to open instead: %s',
    async (startPath) => {
      serving(() => refusing('forbidden', 'permission denied: /Users/me'));
      render(dialog(startPath));

      expect(await screen.findByText(forbidden('~'))).toBeInTheDocument();
      expect(path()).toBe('~');
      expect(home()).toBeNull();
    },
  );

  it('is forgotten for the home folder, which is what Retry reads from then on', async () => {
    const asked: (string | undefined)[] = [];
    serving((at) => {
      asked.push(at);
      return refusing('forbidden', 'permission denied');
    });
    render(dialog(DEV.path));
    await userEvent.click(await screen.findByRole('button', { name: 'Open home folder' }));

    await standsIn('~');
    expect(says(forbidden('~'))).toBe(true);
    expect(home()).toBeNull();

    await userEvent.click(retry()!);
    await waitFor(() => expect(asked).toEqual([DEV.path, undefined, undefined]));
  });
});

describe('a folder that could not be opened from the list', () => {
  it.each([
    ['forbidden', forbidden('web')],
    ['not_found', missing('web')],
  ])('is named where the computer refuses it, and the list is the way on: %s', async (code, sentence) => {
    serving((at) => (at === WEB.path ? refusing(code, `cannot read ${at}`) : readable(at)));
    render(dialog(DEV.path));
    await standsIn('~/dev');

    await userEvent.click(row('web'));
    expect(await screen.findByText(sentence)).toBeInTheDocument();
    expect(path()).toBe('~/dev');
    expect(row(strings.newSession.browseUp)).toBeInTheDocument();
    expect(retry()).toBeNull();
    expect(home()).toBeNull();
  });

  it('leaves the list on screen, with the reason until the next one is read', async () => {
    const gateway = later();
    serving((at) => {
      if (at === WEB.path) return refusing('device_offline', 'device is offline');
      return at === GATEWAY.path ? gateway.answer : readable(at);
    });
    render(dialog(DEV.path));
    await standsIn('~/dev');

    await userEvent.click(row('web'));
    expect(await screen.findByText(strings.errors.deviceOffline)).toBeInTheDocument();
    expect(path()).toBe('~/dev');
    expect(row('web')).toBeInTheDocument();
    expect(retry()).toBeNull();

    await userEvent.click(row('gateway'));
    expect(says(strings.errors.deviceOffline)).toBe(true);
    gateway.give(GATEWAY);
    await standsIn('~/dev/gateway');
    expect(says(strings.errors.deviceOffline)).toBe(false);
  });

  it('opens by itself once there is a connection', async () => {
    serving(readable);
    render(dialog(DEV.path));
    await standsIn('~/dev');

    connection('reconnecting');
    await userEvent.click(row('web'));
    expect(await screen.findByText(strings.errors.disconnected)).toBeInTheDocument();
    expect(row('web')).toBeInTheDocument();

    connection('open');
    expect(says(strings.errors.disconnected)).toBe(false);
    await standsIn('~/dev/web');
  });

  it('is not said again for another that is read once there is a connection', async () => {
    const gateway = later();
    serving((at) => {
      if (at === WEB.path) return refusing('device_offline', 'device is offline');
      return at === GATEWAY.path ? gateway.answer : readable(at);
    });
    render(dialog(DEV.path));
    await standsIn('~/dev');
    await userEvent.click(row('web'));
    expect(await screen.findByText(strings.errors.deviceOffline)).toBeInTheDocument();

    connection('reconnecting');
    await userEvent.click(row('gateway'));
    expect(await screen.findByText(strings.errors.disconnected)).toBeInTheDocument();
    expect(says(strings.errors.deviceOffline)).toBe(false);

    connection('open');
    expect(says(strings.errors.deviceOffline)).toBe(false);
    gateway.give(GATEWAY);
    await standsIn('~/dev/gateway');
  });

  it('does not open under a name that is being typed for the folder on screen', async () => {
    serving(readable);
    render(dialog(DEV.path));
    await standsIn('~/dev');
    connection('reconnecting');
    await userEvent.click(row('web'));
    expect(await screen.findByText(strings.errors.disconnected)).toBeInTheDocument();

    await userEvent.click(row(strings.newSession.newFolder));
    await userEvent.type(screen.getByLabelText(strings.newSession.newFolderName), 'notes');
    connection('open');
    await settled();

    expect(path()).toBe('~/dev');
    expect(screen.getByLabelText(strings.newSession.newFolderName)).toHaveValue('notes');
  });
});

describe('the folder on screen', () => {
  it('is the last one pressed, whichever is answered first', async () => {
    const web = later();
    serving((at) => (at === WEB.path ? web.answer : readable(at)));
    render(dialog(DEV.path));
    await standsIn('~/dev');

    await userEvent.click(row('web'));
    await userEvent.click(row('gateway'));
    await standsIn('~/dev/gateway');
    web.give(WEB);
    await settled();
    expect(path()).toBe('~/dev/gateway');
  });

  it('stays when the page has another one to begin with', async () => {
    serving(readable);
    const { rerender } = render(dialog(DEV.path));
    await standsIn('~/dev');
    await userEvent.click(row('web'));
    await standsIn('~/dev/web');

    rerender(dialog());
    await settled();
    expect(path()).toBe('~/dev/web');
  });
});
