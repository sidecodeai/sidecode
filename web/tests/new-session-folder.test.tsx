/**
 * The folder a new session starts in (`features/sessions/start`): the one the
 * computer was last used in until the person picks, types or browses to
 * another, what the page says about it, and a worktree of its own inside it.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { devices } from '../mock/fixtures';
import { StartForm } from '../src/features/sessions/start/StartForm';
import { RequestError } from '../src/lib/ws';
import { useConnection } from '../src/stores/connection';
import { useStart } from '../src/stores/start';
import { strings } from '../src/strings';
import { answering, begin, computer, field, folder, freshTab, openStart, settled } from './startPage';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const asked = (type: string) =>
  rpcMock.mock.calls.filter(([name]) => name === type).map(([, params]) => params as Record<string, unknown>);
const path = () => screen.getByRole('textbox', { name: strings.newSession.workingDirectory });
const recents = () => screen.getByRole('group', { name: strings.start.recent });
const isolate = () => screen.queryByRole('switch', { name: strings.start.worktree });
const startedIn = async (): Promise<unknown> => {
  await userEvent.click(begin());
  await waitFor(() => expect(asked('session.create')).toHaveLength(1));
  return asked('session.create')[0]?.cwd;
};

/** What the computer says of a folder arrives only once the path has stood still. */
const SOON = { timeout: 3_000 };

beforeEach(() => {
  rpcMock.mockReset();
  rpcMock.mockImplementation(answering());
  freshTab();
});

describe('the folder a session starts in', () => {
  it('is the one last used on the computer, by its short name, and the start is given it whole', async () => {
    openStart();
    await settled();

    expect(folder()).toHaveAccessibleName('Folder, ~/dev/gateway');
    expect(await startedIn()).toBe('/Users/me/dev/gateway');
  });

  it('is the home of a computer that has none yet', async () => {
    rpcMock.mockImplementation(
      answering({ 'device.dirs': () => ({ path: '/Users/me', parent: null, entries: [], recent: [] }) }),
    );
    openStart();
    await settled();

    expect(folder()).toHaveAccessibleName('Folder, ~');
    expect(screen.queryByRole('group', { name: strings.start.recent })).not.toBeInTheDocument();
    expect(await startedIn()).toBe('/Users/me');
  });

  it('is home by its short name when the computer could not say', async () => {
    rpcMock.mockImplementation(
      answering({
        'device.dirs': () => {
          throw new RequestError({ code: 'timeout', message: '' });
        },
      }),
    );
    openStart();
    await settled();

    expect(await startedIn()).toBe('~');
  });

  it('is not known until the computer has said, and nothing starts before', () => {
    rpcMock.mockImplementation(answering({ 'device.dirs': () => new Promise(() => undefined) }));
    openStart();

    expect(folder()).toBeDisabled();
    expect(begin()).toBeDisabled();
    // What the session is about can be written meanwhile.
    expect(field()).toBeEnabled();
  });

  it('is asked for once the connection is there, and stays when it comes back', async () => {
    useConnection.setState({ status: 'connecting' });
    openStart();
    expect(rpcMock).not.toHaveBeenCalled();

    act(() => useConnection.setState({ status: 'open' }));
    await settled();
    await userEvent.click(within(recents()).getByRole('button', { name: /web/ }));

    act(() => useConnection.setState({ status: 'reconnecting' }));
    act(() => useConnection.setState({ status: 'open' }));
    await waitFor(() => expect(asked('device.dirs').filter((p) => p.path === undefined)).toHaveLength(2));
    expect(folder()).toHaveTextContent('~/dev/web');
  });
});

describe('another folder', () => {
  it('is one press away among the three used last, each with where it is and when', async () => {
    openStart();
    await settled();
    const rows = within(recents()).getAllByRole('button');
    expect(rows.map((row) => row.textContent)).toEqual([
      'gateway · ~/dev · 1h ago',
      'web · ~/dev · 2h ago',
      'notes · ~ · 3h ago',
    ]);

    await userEvent.click(rows[1]!);
    expect(folder()).toHaveTextContent('~/dev/web');
    expect(await startedIn()).toBe('/Users/me/dev/web');
  });

  it('is picked from the longer list in its panel, which marks the one it is on', async () => {
    openStart();
    await settled();
    await userEvent.click(folder());
    const rows = within(screen.getByRole('listbox', { name: strings.start.recent })).getAllByRole('option');
    expect(rows.map((row) => row.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false', 'false']);

    await userEvent.click(rows[3]!);
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(folder()).toHaveFocus();
    expect(folder()).toHaveTextContent('~/dev/ios');
  });

  it('is typed in the panel, where Enter closes it and starts nothing', async () => {
    openStart();
    await settled();
    await userEvent.click(folder());
    expect(path()).toHaveFocus();
    expect(path()).toHaveValue('/Users/me/dev/gateway');

    await userEvent.clear(path());
    await userEvent.type(path(), '~/dev/orbit');
    expect(await screen.findByText(strings.newSession.dirExists, {}, SOON)).toBeInTheDocument();
    await userEvent.keyboard('{Enter}');

    expect(screen.queryByRole('textbox', { name: strings.newSession.workingDirectory })).not.toBeInTheDocument();
    expect(folder()).toHaveAccessibleName('Folder, ~/dev/orbit');
    expect(folder()).toHaveFocus();
    expect(asked('session.create')).toHaveLength(0);
    expect(await startedIn()).toBe('~/dev/orbit');
  });

  it('left empty is the usual one again', async () => {
    openStart();
    await settled();
    await userEvent.click(folder());
    await userEvent.clear(path());

    expect(path()).toHaveValue('');
    expect(folder()).toHaveTextContent('~/dev/gateway');
    await userEvent.keyboard('{Escape}');
    expect(await startedIn()).toBe('/Users/me/dev/gateway');
  });

  it('is browsed to from the panel, starting where the page stands', async () => {
    openStart();
    await settled();
    await userEvent.click(folder());
    await userEvent.click(screen.getByRole('button', { name: strings.start.chooseFolder }));

    const dialog = await screen.findByRole('dialog');
    await waitFor(() =>
      expect(asked('device.dirs')).toContainEqual({ device_id: 'dev-mac', path: '/Users/me/dev/gateway' }),
    );
    const pick = within(dialog).getByRole('button', { name: strings.newSession.browseUse });
    await waitFor(() => expect(pick).toBeEnabled());
    await userEvent.click(pick);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(folder()).toHaveTextContent('~/dev/gateway');
    expect(useStart.getState().choices.folder).toBe('/Users/me/dev/gateway');
  });

  it('is browsed to from home when the one on the page is not there', async () => {
    rpcMock.mockImplementation(
      answering({
        'device.dirs': ({ path: at }) => {
          if (at !== undefined) throw new RequestError({ code: 'not_found', message: 'no such directory' });
          return { path: '/Users/me', parent: null, entries: [], recent: [] };
        },
      }),
    );
    openStart();
    await settled();
    expect(await screen.findByText(strings.start.missing, {}, SOON)).toBeInTheDocument();
    await userEvent.click(folder());
    await userEvent.click(screen.getByRole('button', { name: strings.start.chooseFolder }));

    const dialog = await screen.findByRole('dialog');
    await waitFor(() =>
      expect(within(dialog).getByRole('button', { name: strings.newSession.browseUse })).toBeEnabled(),
    );
  });

  it('that was typed is kept on another computer, and one that was picked is not', async () => {
    openStart();
    await settled();
    const move = async (name: RegExp) => {
      await userEvent.click(computer());
      await userEvent.click(screen.getByRole('option', { name }));
    };
    await userEvent.click(folder());
    await userEvent.clear(path());
    await userEvent.type(path(), '~/dev/orbit{Enter}');
    await move(/ci-runner-01/);
    expect(folder()).toHaveTextContent('~/dev/orbit');

    await waitFor(() => expect(within(recents()).getAllByRole('button')).toHaveLength(1));
    await userEvent.click(within(recents()).getByRole('button', { name: /api/ }));
    await move(/mac-studio-office/);
    await waitFor(() => expect(folder()).toHaveTextContent('~/dev/gateway'));
  });
});

describe('what the page says of the folder', () => {
  const says = async (words: string) =>
    expect(await screen.findByText(words, { exact: false }, SOON)).toBeInTheDocument();

  it('is its branch, and that it has changes that are not committed', async () => {
    rpcMock.mockImplementation(
      answering({ 'device.git': () => ({ is_repo: true, branch: 'vite-6', dirty: true }) }),
    );
    openStart();
    await settled();

    await says(strings.start.branch('vite-6'));
    await says(strings.start.uncommitted);
  });

  it('is that it is no repository, where no worktree can be made', async () => {
    rpcMock.mockImplementation(
      answering({ 'device.git': () => ({ is_repo: false, branch: null, dirty: false }) }),
    );
    openStart();
    await settled();

    await says(strings.start.noRepo);
    expect(isolate()).not.toBeInTheDocument();
  });

  it('is that it is not there, only when the computer said so', async () => {
    const dirs = (code: string) =>
      answering({
        'device.dirs': ({ path: at }) => {
          if (at !== undefined) throw new RequestError({ code, message: 'no' });
          return { path: '/Users/me', parent: null, entries: [], recent: [] };
        },
      });
    rpcMock.mockImplementation(dirs('not_found'));
    const { unmount } = openStart();
    await settled();
    await says(strings.start.missing);
    unmount();

    rpcMock.mockReset();
    rpcMock.mockImplementation(dirs('timeout'));
    openStart();
    await settled();
    await waitFor(() => expect(asked('device.dirs')).toHaveLength(2), SOON);
    expect(screen.queryByText(strings.start.missing)).not.toBeInTheDocument();
  });
});

describe('a worktree of its own', () => {
  it('is off until it is asked for, and then goes with the start', async () => {
    openStart();
    await settled();
    await waitFor(() => expect(isolate()).toBeInTheDocument(), SOON);
    expect(isolate()).toHaveAttribute('aria-checked', 'false');

    await userEvent.click(isolate()!);
    expect(isolate()).toHaveAttribute('aria-checked', 'true');
    await startedIn();
    expect(asked('session.create')[0]).toMatchObject({ worktree: true });
  });

  it('is offered only with an agent that takes one', async () => {
    const [first] = devices;
    const agents = first!.agents.map((agent) =>
      agent.agent === 'codex'
        ? { ...agent, capabilities: agent.capabilities.filter((name) => name !== 'worktree') }
        : agent,
    );
    const device = { ...first!, agents };
    render(<StartForm device={device} online={[device]} fieldRef={{ current: null }} />);
    await settled();
    await waitFor(() => expect(isolate()).toBeInTheDocument(), SOON);
    await userEvent.click(isolate()!);

    await userEvent.click(screen.getByRole('radio', { name: 'Codex' }));
    expect(isolate()).not.toBeInTheDocument();
    await startedIn();
    expect(asked('session.create')[0]).not.toHaveProperty('worktree');
  });

  it('is not asked for in a folder that has no repository', async () => {
    rpcMock.mockImplementation(
      answering({
        'device.git': ({ path: at }) => ({ is_repo: at !== '/Users/me/notes', branch: 'main', dirty: false }),
      }),
    );
    openStart();
    await settled();
    await waitFor(() => expect(isolate()).toBeInTheDocument(), SOON);
    await userEvent.click(isolate()!);
    await userEvent.click(within(recents()).getByRole('button', { name: /notes/ }));
    expect(await screen.findByText(strings.start.noRepo, {}, SOON)).toBeInTheDocument();

    expect(await startedIn()).toBe('/Users/me/notes');
    expect(asked('session.create')[0]).not.toHaveProperty('worktree');
  });
});
