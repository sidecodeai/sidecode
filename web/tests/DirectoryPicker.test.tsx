/**
 * A37 — the directory picker makes a folder. `docs/DESIGN.md` § "The three
 * screens" (New session): it asks for one name, makes that directory inside
 * the one on screen, then stands in the new, empty folder so the same choose
 * action picks it. A clash is said beside the name and the name is kept.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DirectoryPicker } from '../src/features/sessions/DirectoryPicker';
import { rpc } from '../src/lib/gateway';
import { noConnection, RequestError } from '../src/lib/ws';
import { useConnection } from '../src/stores/connection';
import { strings, stringTables, type StringTable } from '../src/strings';

vi.mock('../src/lib/gateway', () => ({
  rpc: vi.fn(),
  getSocket: () => null,
  setSocket: () => undefined,
}));

const HOME = {
  path: '/Users/me/dev',
  parent: '/Users/me',
  entries: [{ name: 'remote-control', path: '/Users/me/dev/remote-control', is_git: true }],
  recent: [],
};

const MADE = {
  path: '/Users/me/dev/new-project',
  parent: '/Users/me/dev',
  entries: [],
  recent: [],
};

const onPick = vi.fn();
const onClose = vi.fn();

/** Every listing answered from `HOME`, with `device.mkdir` left to each test. */
function servingHome(mkdir: (params: Record<string, unknown>) => unknown): void {
  vi.mocked(rpc).mockImplementation((async (method: string, params: Record<string, unknown>) => {
    if (method === 'device.dirs') return HOME;
    if (method === 'device.mkdir') return mkdir(params);
    throw new Error(`unexpected ${method}`);
  }) as unknown as typeof rpc);
}

const renderPicker = () =>
  render(<DirectoryPicker open deviceId="dev-mac" onClose={onClose} onPick={onPick} />);

/** Where the picker stands, name by name: each is a box of its own, which a line takes whole. */
const place = (): (string | null)[] =>
  [...document.querySelectorAll('.picker-path > .path-part')].map((part) => part.textContent);

const standsIn = (...names: string[]): Promise<void> => waitFor(() => expect(place()).toEqual(names));

/** Opens the picker, waits for its first listing, and reveals the name row. */
async function openNewFolder(): Promise<void> {
  renderPicker();
  await standsIn('~/', 'dev');
  await userEvent.click(screen.getByRole('button', { name: strings.newSession.newFolder }));
}

const nameField = () => screen.getByLabelText(strings.newSession.newFolderName);

/** What a rule of the dialog's stylesheet, or of another, declares. */
const rule = (selector: string, path = 'features/sessions/sessions.css'): string => {
  const css = readFileSync(join(process.cwd(), 'src', path), 'utf8');
  return css.slice(css.indexOf(`\n${selector} {`)).split('}')[0] ?? '';
};

/** All that is said of folders, from the page that starts a session to the menu of the one started. */
const saidOfFolders = ({ start, newSession, bar }: StringTable): string =>
  [
    newSession.workingDirectory,
    start.chooseFolder,
    newSession.browseTitle,
    newSession.browseUse,
    newSession.browseEmpty,
    newSession.browseHome,
    newSession.browseForbidden('dev'),
    newSession.browseMissing('dev'),
    newSession.newFolder,
    newSession.newFolderName,
    newSession.newFolderExists,
    newSession.newFolderForbidden,
    bar.folder,
  ].join('\n');

beforeEach(() => {
  onPick.mockReset();
  onClose.mockReset();
  vi.mocked(rpc).mockReset();
  useConnection.setState({ status: 'open' });
});

describe('the directory picker', () => {
  it('has one word for a folder in each language, which is the one on the button that opens it', () => {
    expect(saidOfFolders(stringTables.en)).not.toMatch(/director/i);
    expect(saidOfFolders(stringTables['zh-Hans'])).not.toMatch(/目录/);
  });

  it('keeps what can be done about a folder it could not read in one row, which only large text breaks', () => {
    expect(rule('.picker-unread-acts')).toMatch(/display: flex;\s+flex-wrap: wrap;\s+justify-content: center/);
  });

  it('ends a line of its path after a "/", and inside a name only where that is longer than the line', () => {
    expect(rule('.path-part', 'components/ui.css')).toMatch(/display: inline-block;\s+max-width: 100%/);
    expect(rule('.picker-path')).toMatch(/overflow-wrap: anywhere/);
    expect(rule('.picker-path')).not.toMatch(/word-break/);
  });

  it('breaks a name that is longer than the line in what it says of that folder, too', () => {
    expect(rule('.picker-unread')).toMatch(/overflow-wrap: anywhere/);
    expect(rule('.picker-head + .form-error')).toMatch(/overflow-wrap: anywhere/);
  });

  it('puts New folder under the path where large text leaves the path too little beside it', () => {
    expect(rule('.picker-head')).toMatch(/flex-wrap: wrap/);
    expect(rule('.picker-path')).toMatch(/flex: 1 1 [\d.]+em/);
  });

  it('puts both buttons under the name together where large text leaves that too little beside them', async () => {
    expect(rule('.picker-new-row')).toMatch(/flex-wrap: wrap/);
    expect(rule('.picker-new-row > .field')).toMatch(/flex: 1 1 [\d.]+em/);

    servingHome(() => MADE);
    await openNewFolder();
    const create = screen.getByRole('button', { name: strings.newSession.newFolderCreate });
    expect(create.parentElement).toHaveClass('picker-new-acts');
    expect(create.parentElement).not.toContainElement(nameField());
    expect(create.nextElementSibling).toHaveTextContent(strings.common.cancel);
  });

  it('is as tall in both rows as their text and the room around it, which is what they always were', () => {
    // 28 and 32 px at 13 px, the size of their text.
    expect(rule('.picker-head .btn')).toMatch(/height: calc\(20em \/ 13 \+ 8px\)/);
    expect(rule('.picker-new-row .btn')).toMatch(/height: calc\(20em \/ 13 \+ 12px\)/);
  });

  it("keeps a folder's marks whole beside a name that takes more than its row", () => {
    expect(rule('.picker-list svg')).toMatch(/flex: none/);
    expect(rule('.picker-list .mono')).toMatch(/min-width: 0/);
    expect(rule('.picker-list .mono')).toMatch(/overflow-wrap: anywhere/);
  });

  it('makes the folder, stands in it, and picks it', async () => {
    servingHome(() => MADE);
    await openNewFolder();

    await userEvent.type(nameField(), 'new-project');
    await userEvent.click(screen.getByRole('button', { name: strings.newSession.newFolderCreate }));

    await waitFor(() =>
      expect(rpc).toHaveBeenCalledWith('device.mkdir', {
        device_id: 'dev-mac',
        path: '/Users/me/dev',
        name: 'new-project',
      }),
    );

    // The reply is the new directory's own listing: the picker stands in it.
    await standsIn('~/', 'dev/', 'new-project');
    expect(screen.getByText(strings.newSession.browseEmpty)).toBeInTheDocument();
    expect(screen.queryByLabelText(strings.newSession.newFolderName)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: strings.newSession.browseUse }));
    expect(onPick).toHaveBeenCalledWith('/Users/me/dev/new-project');
  });

  it('sends the name on Enter', async () => {
    servingHome(() => MADE);
    await openNewFolder();

    await userEvent.type(nameField(), 'new-project{Enter}');

    await waitFor(() =>
      expect(rpc).toHaveBeenCalledWith(
        'device.mkdir',
        expect.objectContaining({ name: 'new-project' }),
      ),
    );
  });

  it('says a clash beside the name and keeps the name', async () => {
    servingHome(() => {
      throw new RequestError({ code: 'conflict', message: 'a folder with that name exists' });
    });
    await openNewFolder();

    await userEvent.type(nameField(), 'remote-control{Enter}');

    expect(await screen.findByText(strings.newSession.newFolderExists)).toBeInTheDocument();
    expect(nameField()).toHaveValue('remote-control');
    // Still in the directory it was asked for.
    expect(place()).toEqual(['~/', 'dev']);
  });

  it('says in words of its own that no folder may be made there, and keeps the name', async () => {
    servingHome(() => {
      throw new RequestError({ code: 'forbidden', message: 'permission denied: /Users/me/dev' });
    });
    await openNewFolder();

    await userEvent.type(nameField(), 'new-project{Enter}');

    expect(await screen.findByText('SideCode is not allowed to make a folder here.')).toBeInTheDocument();
    expect(nameField()).toHaveValue('new-project');
    expect(place()).toEqual(['~/', 'dev']);
  });

  it('shows what the device said about a name it refused', async () => {
    servingHome(() => {
      throw new RequestError({ code: 'bad_request', message: 'a name cannot contain a slash' });
    });
    await openNewFolder();

    await userEvent.type(nameField(), 'a/b{Enter}');

    expect(await screen.findByText('a name cannot contain a slash')).toBeInTheDocument();
    expect(nameField()).toHaveValue('a/b');
  });

  it('takes back that there is no connection once there is one, and sends nothing by itself', async () => {
    let sent = 0;
    servingHome(() => {
      sent += 1;
      throw noConnection();
    });
    await openNewFolder();
    act(() => useConnection.setState({ status: 'reconnecting' }));
    await userEvent.type(nameField(), 'new-project{Enter}');
    expect(await screen.findByText(strings.errors.disconnected)).toBeInTheDocument();

    act(() => useConnection.setState({ status: 'open' }));
    expect(screen.queryByText(strings.errors.disconnected)).not.toBeInTheDocument();
    expect(nameField()).toHaveValue('new-project');
    expect(sent).toBe(1);
  });

  it('hides the row on Cancel and on Escape, without closing the picker', async () => {
    servingHome(() => MADE);
    await openNewFolder();

    await userEvent.click(screen.getAllByRole('button', { name: strings.common.cancel })[0]!);
    expect(screen.queryByLabelText(strings.newSession.newFolderName)).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: strings.newSession.newFolder }));
    await userEvent.type(nameField(), 'draft{Escape}');

    expect(screen.queryByLabelText(strings.newSession.newFolderName)).not.toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });

  it('leaves the row behind when the listing changes', async () => {
    servingHome(() => MADE);
    await openNewFolder();

    await userEvent.click(screen.getByRole('button', { name: /remote-control/ }));

    await waitFor(() =>
      expect(screen.queryByLabelText(strings.newSession.newFolderName)).not.toBeInTheDocument(),
    );
  });

  it('will not send an empty name, and holds still while one is in flight', async () => {
    let settle: ((listing: typeof MADE) => void) | undefined;
    servingHome(
      () =>
        new Promise((resolve) => {
          settle = resolve;
        }),
    );
    await openNewFolder();

    const create = screen.getByRole('button', { name: strings.newSession.newFolderCreate });
    expect(create).toBeDisabled();

    await userEvent.type(nameField(), 'new-project{Enter}');
    await waitFor(() => expect(create).toBeDisabled());
    expect(nameField()).toBeDisabled();

    settle?.(MADE);
    await standsIn('~/', 'dev/', 'new-project');
  });
});
