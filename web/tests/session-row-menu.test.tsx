/**
 * The menu of a session's row (`features/sessions/useSessionMenu.tsx`): Rename and Close, the same
 * in both lists and however it is opened. What Rename leads to, and More itself, is in
 * tests/session-rename-entries.test.tsx; which sessions can be closed, and what is asked before
 * one is, in tests/SessionsPage.test.tsx, from the cross that stands on the row as well.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { Sidebar } from '../src/features/chat/Sidebar';
import { SessionsPage } from '../src/features/sessions/SessionsPage';
import { useDevices } from '../src/stores/devices';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { devices, sessions } from '../mock/fixtures';

/** Driven by the device and at rest, driven by it and at work, held by a terminal, and in the Archive. */
const AT_REST = 'iOS push tokens';
const AT_WORK = 'Fix flaky auth test';
const IN_TERMINAL = 'Refactor relay routing';
const ARCHIVED = 'Rewrite the pairing docs';

const realClose = useSessions.getState().close;

beforeEach(() => {
  useDevices.setState({ devices: [...devices], loaded: true, error: null });
  useSessions.setState({
    sessions: Object.fromEntries(sessions.map((s) => [keyOf(s), s])),
    loaded: true,
    agentFilter: null,
    statusFilter: 'all',
  });
  useSettings.setState({ collapsedDevices: [], archiveExpanded: ['dev-mac'], language: 'en' });
});

afterEach(() => {
  vi.restoreAllMocks();
  useSessions.setState({ close: realClose });
  useSettings.setState({ archiveExpanded: [], language: 'en' });
});

/** The device answers every Close with the session closed, unowned and stopped. */
const closes = (): string[] => {
  const closed: string[] = [];
  useSessions.setState({
    close: async (session) => {
      closed.push(session.session_id);
      useSessions.getState().upsert({ ...session, archived: true, control: 'none', state: 'stopped' });
    },
  });
  return closed;
};

const goOffline = () =>
  act(() =>
    useDevices.setState({
      devices: devices.map((d) => (d.device_id === 'dev-mac' ? { ...d, online: false } : d)),
    }),
  );

const rowFor = (title: string): HTMLElement => {
  const row = screen.getByText(title).closest<HTMLElement>('.session-item');
  if (!row) throw new Error(`no row for ${title}`);
  return row;
};

const moreOn = (title: string): HTMLElement | null =>
  within(rowFor(title)).queryByRole('button', { name: strings.a11y.openMenu });

const openMore = async (title: string): Promise<void> => {
  const more = moreOn(title);
  if (!more) throw new Error(`no More on ${title}`);
  await userEvent.click(more);
};

/** What the open menu holds, from the top, its rule as a dash. */
const held = (): (string | null)[] =>
  [...screen.getByRole('menu').children].map((row) =>
    row.getAttribute('role') === 'separator' ? '-' : row.textContent,
  );

const itemNamed = (name: string): HTMLElement => screen.getByRole('menuitem', { name });
const dialog = (): HTMLElement => screen.getByRole('dialog');

/** More on the lowest row of the window, with no room for the menu under it. */
const LOWEST = new DOMRect(900, window.innerHeight - 40, 28, 28);

/** jsdom lays nothing out, so where the two stand is said here. */
const standAtTheFoot = (): void => {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    if (this.matches('.popover-panel')) return new DOMRect(0, 0, 200, 96);
    return this.matches('.session-item-more') ? LOWEST : new DOMRect();
  });
};

/** How far down the window the open menu reaches. */
const menuEnd = (): number => {
  const { style } = screen.getByRole('menu').closest<HTMLElement>('.popover-panel')!;
  return window.innerHeight - Number.parseFloat(style.bottom);
};

describe.each([
  ['on the Sessions page', () => <SessionsPage />],
  ['in the chat sidebar', () => <Sidebar activeKey={null} deviceId={null} onNewSession={vi.fn()} />],
])("a row's menu %s", (_where, list) => {
  const show = () => render(<MemoryRouter>{list()}</MemoryRouter>);

  it('has Rename and, under a rule, Close session, from More and from a right-click', async () => {
    show();

    await openMore(AT_REST);
    expect(held()).toEqual(['Rename', '-', 'Close session']);
    expect(itemNamed('Close session')).toHaveClass('danger-text');
    expect(itemNamed('Rename')).not.toHaveClass('danger-text');
    await userEvent.keyboard('{Escape}');

    fireEvent.contextMenu(rowFor(AT_REST), { clientX: 60, clientY: 200 });
    expect(held()).toEqual(['Rename', '-', 'Close session']);
  });

  it('closes a session at rest at once, and the row goes to the Archive', async () => {
    const closed = closes();
    show();
    expect(rowFor(AT_REST).parentElement).toBe(rowFor(AT_WORK).parentElement);

    await openMore(AT_REST);
    await userEvent.click(itemNamed('Close session'));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(closed).toEqual(['ses-push']);
    expect(rowFor(AT_REST).parentElement).toBe(rowFor(ARCHIVED).parentElement);
  });

  it('asks first while the agent is at work, and hands the focus back to More', async () => {
    const closed = closes();
    show();

    await openMore(AT_WORK);
    await userEvent.click(itemNamed('Close session'));
    expect(dialog()).toHaveTextContent(strings.sessions.closeBody);
    await userEvent.click(within(dialog()).getByRole('button', { name: strings.common.cancel }));

    expect(closed).toEqual([]);
    expect(moreOn(AT_WORK)).toHaveFocus();

    await openMore(AT_WORK);
    await userEvent.click(itemNamed('Close session'));
    await userEvent.click(within(dialog()).getByRole('button', { name: strings.sessions.close }));

    expect(closed).toEqual(['ses-flaky']);
  });

  it('has only what can be done with the session', async () => {
    show();
    await openMore(ARCHIVED);
    expect(held()).toEqual(['Rename']);
    await userEvent.keyboard('{Escape}');

    // An offline device renames nothing, and still has its session given up.
    goOffline();
    await openMore(AT_REST);
    expect(held()).toEqual(['Close session']);
  });

  it('leaves More free on the lowest row, where a second press closes the menu and not the session', async () => {
    const closed = closes();
    standAtTheFoot();
    show();

    await openMore(AT_REST);
    expect(menuEnd()).toBeLessThanOrEqual(LOWEST.top);
    await openMore(AT_REST);

    expect(screen.queryByRole('menu')).toBeNull();
    expect(closed).toEqual([]);
    expect(moreOn(AT_REST)).toBeInTheDocument();
  });

  it('is not there where nothing can be done, and the browser keeps its own', () => {
    goOffline();
    show();

    expect(moreOn(IN_TERMINAL)).toBeNull();
    expect(fireEvent.contextMenu(rowFor(IN_TERMINAL))).toBe(true);
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('is in Chinese when the interface is', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    show();

    await openMore(AT_REST);

    expect(held()).toEqual(['重命名', '-', '关闭会话']);
  });
});

/** jsdom has no pointer to leave out, so what a touch screen draws is read from the stylesheet. */
describe("a row's buttons where nothing hovers", () => {
  const sheet = readFileSync(
    join(process.cwd(), 'src', 'features', 'sessions', 'sessionLine.css'),
    'utf8',
  ).replace(/\/\*[\s\S]*?\*\//g, '');
  const touch = sheet.slice(sheet.indexOf('@media (hover: none) {') + '@media (hover: none) {'.length);

  const ruleOf = (selector: string): string => {
    const start = touch.indexOf(`${selector} {`);
    expect(start, selector).toBeGreaterThan(-1);
    return touch.slice(touch.indexOf('{', start) + 1, touch.indexOf('}', start));
  };

  it('are More alone, on every row of the Sessions page and the selected one of the sidebar', () => {
    expect(ruleOf('.session-item > .session-close')).toContain('display: none');

    expect(ruleOf('.session-item > .session-item-more')).toContain('pointer-events: none');
    const drawn = ruleOf('.session-item:is(.full, .active, .menu-open) > .session-item-more');
    expect(drawn).toContain('opacity: 1');
    expect(drawn).toContain('pointer-events: auto');
  });

  it('are 44 px to the finger, beside a time that stays', () => {
    // 28 px, and 8 on every side.
    expect(ruleOf('.session-item > .session-item-more::after')).toContain('inset: -8px');
    expect(ruleOf('.session-item.has-more:is(.full, .active) .session-item-time')).toContain('opacity: 1');
  });

  it('go by the classes the two lists give their rows', () => {
    const page = render(
      <MemoryRouter>
        <SessionsPage />
      </MemoryRouter>,
    );
    expect(rowFor(AT_REST)).toHaveClass('full', 'has-more');
    page.unmount();

    render(
      <MemoryRouter>
        <Sidebar activeKey="dev-mac/ses-push" deviceId={null} onNewSession={vi.fn()} />
      </MemoryRouter>,
    );
    expect(rowFor(AT_REST)).toHaveClass('active', 'has-more');
    expect(rowFor(AT_REST)).not.toHaveClass('full');
    expect(rowFor(AT_WORK)).toHaveClass('has-more');
    expect(rowFor(AT_WORK)).not.toHaveClass('full');
    expect(rowFor(AT_WORK)).not.toHaveClass('active');
  });
});
