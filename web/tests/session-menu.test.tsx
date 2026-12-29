/**
 * What "…" in the conversation's header opens: where the session is and what it has used, then what
 * can be done with it — copy its path, rename it (A55), show every step or only the short lines
 * (A41), and close it, which asks first wherever a session's row would (A39, A61).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { ChatHeader } from '../src/features/chat/ChatHeader';
import { RequestError } from '../src/lib/ws';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { claudeAgent, claudeNoShim, devices, sessions } from '../mock/fixtures';
import type { AgentInfo, Device, Session } from '../src/protocol/types';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const mac = devices[0]!;
const running = sessions.find((s) => s.session_id === 'ses-flaky')!;
const idle: Session = { ...running, state: 'idle', turn: null };
const inTerminal = sessions.find((s) => s.session_id === 'ses-terminal')!;

const page = (
  over: { session?: Session; agent?: AgentInfo | null; device?: Device | null } = {},
) => (
  <MemoryRouter>
    <ChatHeader
      session={over.session ?? idle}
      agent={over.agent === undefined ? claudeAgent : over.agent}
      device={over.device === undefined ? mac : over.device}
      todos={[]}
    />
  </MemoryRouter>
);
const header = (over: Parameters<typeof page>[0] = {}) => render(page(over));

const more = (): HTMLElement => screen.getByRole('button', { name: strings.bar.more });
const menu = (): HTMLElement | null => screen.queryByRole('menu', { name: strings.bar.details });
const item = (name: string): HTMLElement => within(menu()!).getByRole('menuitem', { name });
const labels = (): (string | null)[] =>
  [...menu()!.querySelectorAll('.menu-item')].map((entry) => entry.textContent?.trim() ?? null);

async function openMenu(over: Parameters<typeof header>[0] = {}) {
  const view = header(over);
  const user = userEvent.setup();
  await user.click(more());
  return { user, view };
}

beforeEach(() => {
  rpcMock.mockReset();
  useSettings.setState({ language: 'en', timelineDetail: 'simple' });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('what it says of the session', () => {
  /** Each fact by its name. */
  const facts = (): Record<string, string | null> =>
    Object.fromEntries(
      screen.getAllByRole('term').map((term) => [term.textContent, term.nextElementSibling?.textContent ?? null]),
    );

  it('is where it is, and what it has used', async () => {
    await openMenu({ session: running });

    expect(facts()).toEqual({
      Computer: 'mac-studio-office',
      Folder: '~/dev/remote-control/gateway',
      Branch: 'main',
      'Tokens used': '48.2k',
      Context: '61.0k / 200k · 31%',
    });
    expect(menu()).toHaveAccessibleDescription(/mac-studio-office/);
  });

  it('leaves out what it does not know: no repository, nothing used, an agent that reports no context', async () => {
    const bare = await openMenu({ session: { ...idle, git: null, usage: null } });
    expect(Object.keys(facts())).toEqual(['Computer', 'Folder']);
    bare.view.unmount();

    // A repository with no branch checked out.
    await openMenu({ session: { ...idle, git: { ...idle.git!, branch: '' }, usage: null } });
    expect(Object.keys(facts())).toEqual(['Computer', 'Folder']);
  });

  it('says that the computer is offline, and names one that is gone by its id', async () => {
    // Two parts of a line of facts: the stylesheet draws the dot, and no line ends on it.
    const computer = () =>
      [...document.querySelectorAll('.chat-facts .facts > span')].map((part) => part.textContent);
    const offline = await openMenu({ device: { ...mac, online: false } });
    expect(computer()).toEqual(['mac-studio-office', 'offline']);
    offline.view.unmount();

    await openMenu({ device: null });
    expect(computer()).toEqual(['dev-mac', 'offline']);
  });
});

describe('the keyboard', () => {
  it('goes through every item and round the ends, and Escape leaves it', async () => {
    const { user } = await openMenu();
    expect(more()).toHaveAttribute('aria-expanded', 'true');
    const walked = [document.activeElement?.textContent?.trim()];
    for (let i = 1; i < labels().length; i += 1) {
      await user.keyboard('{ArrowDown}');
      walked.push(document.activeElement?.textContent?.trim());
    }
    expect(walked).toEqual(labels());
    expect(walked).toEqual(['Copy path', 'Rename', 'Show every step', 'Close session']);

    await user.keyboard('{ArrowDown}');
    expect(item('Copy path')).toHaveFocus();
    await user.keyboard('{End}');
    expect(item('Close session')).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(menu()).toBeNull();
    expect(more()).toHaveFocus();
    expect(more()).toHaveAttribute('aria-expanded', 'false');
  });

  it('leaves it on Tab, back on "…"', async () => {
    const { user } = await openMenu();

    await user.tab();

    expect(menu()).toBeNull();
    expect(more()).toHaveFocus();
  });
});

describe('Copy path', () => {
  it('copies the whole path and says so for a moment, with the menu still open', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    header();
    await user.click(more());

    await user.click(item('Copy path'));

    expect(await navigator.clipboard.readText()).toBe('/Users/me/dev/remote-control/gateway');
    expect(item('Copied')).toHaveFocus();
    expect(screen.getByRole('status')).toHaveTextContent('Copied');
    act(() => void vi.advanceTimersByTime(2000));
    expect(item('Copy path')).toBeInTheDocument();
  });
});

describe('Show every step', () => {
  it("is the account's own detail, changed in place", async () => {
    const { user } = await openMenu();
    const step = () => within(menu()!).getByRole('menuitemcheckbox', { name: 'Show every step' });
    expect(step()).toHaveAttribute('aria-checked', 'false');

    await user.click(step());
    expect(step()).toHaveAttribute('aria-checked', 'true');
    expect(useSettings.getState().timelineDetail).toBe('detailed');

    await user.click(step());
    expect(step()).toHaveAttribute('aria-checked', 'false');
    expect(useSettings.getState().timelineDetail).toBe('simple');
  });
});

describe('Rename', () => {
  it('opens the dialog the title opens, on the body, and gives focus back to "…"', async () => {
    const { user } = await openMenu();

    await user.click(item('Rename'));

    expect(menu()).toBeNull();
    const dialog = screen.getByRole('dialog', { name: strings.sessions.renameTitle });
    expect(within(dialog).getByRole('textbox')).toHaveValue(idle.title);
    // In the header it would lie under the composer.
    expect(dialog.closest('.chat-header')).toBeNull();
    await user.keyboard('{Escape}');
    expect(more()).toHaveFocus();
  });

  it('is not offered where the title is no button', async () => {
    await openMenu({ device: { ...mac, online: false } });

    expect(labels()).not.toContain('Rename');
  });
});

describe('Close session', () => {
  const question = (): HTMLElement | null =>
    screen.queryByRole('dialog', { name: strings.sessions.closeTitle });
  const confirm = (): HTMLElement =>
    within(question()!).getByRole('button', { name: strings.sessions.close });
  const sent = (session: Session) => ['session.archive', { session_id: session.session_id, archived: true }];

  it('closes a session at rest at once', async () => {
    rpcMock.mockResolvedValue({ session: { ...idle, archived: true } });
    const { user } = await openMenu();

    await user.click(item('Close session'));

    expect(rpcMock.mock.calls).toEqual([sent(idle)]);
    expect(menu()).toBeNull();
    expect(question()).toBeNull();
    expect(more()).toHaveFocus();
  });

  it('asks while the agent works, and sends nothing on Cancel', async () => {
    rpcMock.mockResolvedValue({ session: { ...running, archived: true } });
    const { user } = await openMenu({ session: running });

    await user.click(item('Close session'));
    expect(question()).toHaveTextContent(strings.sessions.closeBody);
    expect(question()!.closest('.chat-header')).toBeNull();
    await user.click(within(question()!).getByRole('button', { name: strings.common.cancel }));
    expect(question()).toBeNull();
    expect(rpcMock).not.toHaveBeenCalled();

    await user.click(more());
    await user.click(item('Close session'));
    await user.click(confirm());
    await waitFor(() => expect(question()).toBeNull());
    expect(rpcMock.mock.calls).toEqual([sent(running)]);
  });

  it('asks about the terminal that holds the session, and is not offered where the device cannot close it', async () => {
    const { user, view } = await openMenu({ session: inTerminal });
    await user.click(item('Close session'));
    expect(question()).toHaveTextContent(
      strings.sessions.closeTerminalBody('Claude Code', 'mac-studio-office'),
    );
    view.unmount();

    const older = { ...mac, agents: mac.agents.map((a) => (a.agent === 'claude' ? withoutClose(a) : a)) };
    await openMenu({ session: inTerminal, device: older });
    expect(labels()).not.toContain('Close session');
  });

  it('drops the question when the computer drops out, and does not ask again by itself', async () => {
    const { user, view } = await openMenu({ session: inTerminal });
    await user.click(item('Close session'));
    expect(question()).toBeInTheDocument();

    view.rerender(page({ session: inTerminal, device: { ...mac, online: false } }));
    expect(question()).toBeNull();
    view.rerender(page({ session: inTerminal }));

    expect(question()).toBeNull();
    expect(rpcMock).not.toHaveBeenCalled();
  });

  it('is not offered for a session in the Archive, or once its computer is gone', async () => {
    const archived = await openMenu({ session: { ...idle, archived: true } });
    expect(labels()).not.toContain('Close session');
    archived.view.unmount();

    await openMenu({ device: null, agent: claudeNoShim });
    expect(labels()).not.toContain('Close session');
  });

  it('shows a refusal of one that closed at once, with the way to try again', async () => {
    rpcMock.mockRejectedValueOnce(new RequestError({ code: 'conflict', message: 'busy' }));
    const { user } = await openMenu();

    await user.click(item('Close session'));

    await waitFor(() => expect(question()).toBeInTheDocument());
    expect(within(question()!).getByRole('alert')).toHaveTextContent(strings.sessions.busy);
    rpcMock.mockResolvedValueOnce({ session: { ...idle, archived: true } });
    await user.click(confirm());
    await waitFor(() => expect(question()).toBeNull());
    expect(rpcMock).toHaveBeenCalledTimes(2);
  });
});

function withoutClose(agent: AgentInfo): AgentInfo {
  return { ...agent, capabilities: agent.capabilities.filter((c) => c !== 'close_terminal') };
}
