/**
 * The chat sidebar's list (`docs/DESIGN.md` § "The chat sidebar"): the sessions
 * of every device as the rows any list draws them with (`SessionLine`), and a
 * search of its own at the foot. A turn that runs changes what its row says
 * every two seconds, so nothing but that row is drawn again for it.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router';
import { Sidebar } from '../src/features/chat/Sidebar';
import type * as ActivityLineModule from '../src/features/sessions/activityLine';
import { useDevices } from '../src/stores/devices';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { devices, sessions } from '../mock/fixtures';
import type { Session } from '../src/protocol/types';

/** One call for every row that is drawn, with the session it draws. */
const { drawn } = vi.hoisted(() => ({ drawn: vi.fn() }));

vi.mock('../src/features/sessions/activityLine', async (original) => {
  const real = await original<typeof ActivityLineModule>();
  return {
    ...real,
    activityLine: (...given: Parameters<typeof real.activityLine>) => {
      drawn(given[0].session_id);
      return real.activityLine(...given);
    },
  };
});

const index = (list: Session[]): Record<string, Session> =>
  Object.fromEntries(list.map((s) => [keyOf(s), s]));

beforeEach(() => {
  drawn.mockClear();
  useDevices.setState({ devices, loaded: true, error: null });
  useSessions.setState({
    sessions: index(sessions),
    loaded: true,
    agentFilter: null,
    statusFilter: 'all',
  });
  useSettings.setState({ collapsedDevices: [], archiveExpanded: [], language: 'en' });
});

const Where = () => <span data-testid="where">{useLocation().pathname}</span>;

const showSidebar = (activeKey: string | null = null) =>
  render(
    <MemoryRouter>
      <Sidebar activeKey={activeKey} deviceId={null} onNewSession={vi.fn()} />
      <Where />
    </MemoryRouter>,
  );

const rowOf = (title: string): HTMLElement => {
  const row = screen.getByText(title).closest<HTMLElement>('.session-item');
  if (!row) throw new Error(`no sidebar row for ${title}`);
  return row;
};

const searchField = () => screen.getByLabelText(strings.chat.searchPlaceholder);

describe('the chat sidebar', () => {
  it('draws a session with its project, its time and the ring of what it is doing', () => {
    showSidebar();
    const says = (title: string) => {
      const row = rowOf(title);
      return [
        row.querySelector('.session-item-project')?.textContent,
        row.querySelector('.session-item-time')?.textContent,
        row.querySelector('.agent-disc')?.getAttribute('data-ring'),
      ];
    };

    // Remote and running, a question waiting, and a terminal the device joined, at rest.
    expect(says('Fix flaky auth test')).toEqual(['gateway', '4m', 'working']);
    expect(says('Migrate web to Vite 6')).toEqual(['web', '12m', 'waiting']);
    expect(says('Wire the channel shim')).toEqual(['protocol', '2m', 'none']);
  });

  it('marks the conversation beside it, and no other', () => {
    showSidebar('dev-mac/ses-push');

    const current = document.querySelectorAll('[aria-current="page"]');
    expect(current).toHaveLength(1);
    expect(rowOf('iOS push tokens')).toContainElement(current[0] as HTMLElement);
    expect(rowOf('iOS push tokens')).toHaveClass('active');
  });

  it('opens the session of the row that is pressed', async () => {
    showSidebar();

    await userEvent.click(screen.getByRole('button', { name: /iOS push tokens/ }));

    expect(screen.getByTestId('where')).toHaveTextContent('/sessions/dev-mac/ses-push');
  });

  it('leaves the path and a Close of its own to the list that has room for them', () => {
    showSidebar();

    expect(document.querySelector('.session-item-path')).toBeNull();
    expect(screen.queryByRole('button', { name: strings.sessions.close })).toBeNull();
  });

  it('shares the agent filter with the Sessions page, and leaves the status filter to it', () => {
    useSessions.setState({ agentFilter: 'codex', statusFilter: 'running' });
    showSidebar();

    // A conversation changes status under the reader's eyes, so a status that
    // narrowed this list would drop the open conversation's own row.
    expect(screen.getByText('Typecheck the web app')).toBeInTheDocument();
    expect(screen.getByText('Add OTLP traces')).toBeInTheDocument();
    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();
  });

  /**
   * The sidebar has a search of its own, which reveals groups as the Sessions
   * page's does: a click on a header then changes nothing on screen and would
   * only flip the stored choice, so the header takes none.
   */
  describe('while its own search is showing the groups', () => {
    const deviceHeader = (name: string) => screen.getByRole('button', { name: new RegExp(name) });

    it('takes no click on a device header', async () => {
      showSidebar();
      await userEvent.type(searchField(), 'flaky');

      const header = deviceHeader('mac-studio-office');
      expect(header).toHaveAttribute('aria-disabled', 'true');
      await userEvent.click(header);

      expect(useSettings.getState().collapsedDevices).toEqual([]);
      expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();
    });

    it('takes no click on an Archive header that the search has opened', async () => {
      showSidebar();
      await userEvent.type(searchField(), 'pairing docs');

      const archive = screen.getByRole('button', { name: strings.sessions.archiveGroup(1) });
      expect(archive).toHaveAttribute('aria-disabled', 'true');
      await userEvent.click(archive);

      expect(useSettings.getState().archiveExpanded).toEqual([]);
      expect(screen.getByText('Rewrite the pairing docs')).toBeInTheDocument();
    });

    it('hands the clicks back once the search is cleared', async () => {
      showSidebar();
      await userEvent.type(searchField(), 'flaky');
      await userEvent.clear(searchField());

      expect(deviceHeader('mac-studio-office')).not.toHaveAttribute('aria-disabled');
      await userEvent.click(deviceHeader('mac-studio-office'));
      expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);

      const archive = screen.getByRole('button', { name: strings.sessions.archiveGroup(2) });
      expect(archive).not.toHaveAttribute('aria-disabled');
    });

    it('stays live under a status filter, which the sidebar does not apply', async () => {
      useSessions.setState({ statusFilter: 'running' });
      showSidebar();

      const header = deviceHeader('mac-studio-office');
      expect(header).not.toHaveAttribute('aria-disabled');
      await userEvent.click(header);

      expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);
    });
  });
});

/** The filter is chosen on the Sessions page, so nothing else here would say that it is on. */
describe('a list narrowed to one agent', () => {
  const list = () => screen.getByRole('navigation', { name: strings.nav.sessions });
  const showAll = () => screen.getByRole('button', { name: strings.sessions.showAll });

  it('says so on its first line, and only then', () => {
    useSessions.setState({ agentFilter: 'codex' });
    showSidebar();
    expect(list().firstElementChild).toHaveTextContent('Only Codex · Show all');

    // The status is no filter of this list.
    act(() => useSessions.setState({ agentFilter: null, statusFilter: 'running' }));
    expect(list().firstElementChild).toHaveClass('session-group');
    expect(list()).not.toHaveTextContent('Show all');
  });

  it('is whole again from there, with the focus on what it then begins with', async () => {
    useSessions.setState({ agentFilter: 'codex' });
    showSidebar();

    await userEvent.click(showAll());

    expect(useSessions.getState().agentFilter).toBeNull();
    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();
    expect(list()).not.toHaveTextContent('Show all');
    expect(list().querySelector('button')).toHaveFocus();
  });

  it('offers the same over the words of a list the filter left empty', async () => {
    useSessions.setState({ agentFilter: 'nobody' });
    showSidebar();
    expect(list().firstElementChild).toHaveTextContent('Only nobody · Show all');
    expect(screen.getByRole('status')).toHaveTextContent(strings.sessions.noFilterMatches);

    await userEvent.click(showAll());

    expect(screen.queryByRole('status')).toBeNull();
    expect(list().querySelector('button')).toHaveFocus();
  });

  it('takes no focus when the filter goes any other way', () => {
    useSessions.setState({ agentFilter: 'codex' });
    showSidebar();
    searchField().focus();

    act(() => useSessions.setState({ agentFilter: null }));

    expect(searchField()).toHaveFocus();
  });

  it('says it in Chinese', () => {
    useSettings.setState({ language: 'zh-Hans' });
    useSessions.setState({ agentFilter: 'claude' });
    showSidebar();

    expect(list().firstElementChild).toHaveTextContent('只看 Claude Code · 显示全部');
  });
});

describe('a list with nothing in it', () => {
  it('says that nothing matches the search, and that nothing matches the agent filter', async () => {
    showSidebar();
    await userEvent.type(searchField(), 'zzz');
    expect(screen.getByRole('status')).toHaveTextContent(strings.sessions.noMatches);

    await userEvent.clear(searchField());
    expect(screen.queryByText(strings.sessions.noMatches)).toBeNull();

    act(() => useSessions.setState({ agentFilter: 'nobody' }));
    expect(screen.getByRole('status')).toHaveTextContent(strings.sessions.noFilterMatches);
  });

  it('says where a first session comes from, once there is a computer to run it', () => {
    useSessions.setState({ sessions: {} });
    showSidebar();

    expect(screen.getByRole('navigation')).toHaveTextContent(strings.sessions.empty);
    expect(screen.getByRole('navigation')).toHaveTextContent(strings.sessions.emptyHint);
  });

  it('says how to pair a computer when there is none', () => {
    useSessions.setState({ sessions: {} });
    useDevices.setState({ devices: [], loaded: true });
    showSidebar();

    expect(screen.getByRole('navigation')).toHaveTextContent(strings.devices.empty);
  });

  it('says nothing before the sessions and their computers have been read', () => {
    useSessions.setState({ sessions: {}, loaded: false });
    useDevices.setState({ devices: [], loaded: false });
    showSidebar();
    expect(screen.getByRole('navigation')).toBeEmptyDOMElement();

    // The Sessions page may have asked for the sessions, and left before their computers came.
    act(() => useSessions.getState().replaceAll(sessions));
    expect(screen.getByRole('navigation')).toBeEmptyDOMElement();

    act(() => useDevices.getState().replaceAll(devices));
    expect(rowOf('Fix flaky auth test')).toBeInTheDocument();
  });
});

describe('a turn that runs', () => {
  it('draws its own row again, and no other', () => {
    showSidebar();
    const before = drawn.mock.calls.length;
    expect(before).toBeGreaterThan(5);
    drawn.mockClear();

    const step = { kind: 'step', tool_kind: 'read', text: 'session.py', at: Date.now() } as const;
    act(() => useSessions.getState().setActivity('dev-mac', 'ses-flaky', step));

    expect(rowOf('Fix flaky auth test')).toHaveTextContent('session.py');
    expect(new Set(drawn.mock.calls.flat())).toEqual(new Set(['ses-flaky']));
  });

  it('leaves the rows alone when the page around the list is drawn again', () => {
    const { rerender } = showSidebar('dev-mac/ses-flaky');
    drawn.mockClear();

    rerender(
      <MemoryRouter>
        <Sidebar activeKey="dev-mac/ses-flaky" deviceId={null} onNewSession={vi.fn()} />
        <Where />
      </MemoryRouter>,
    );

    expect(drawn).not.toHaveBeenCalled();
  });

  it('moves its row once there is something newer to sort by', () => {
    showSidebar();
    const placeOf = (title: string) =>
      [...document.querySelectorAll<HTMLElement>('li')].indexOf(rowOf(title));
    // Both are at rest, and the last to change comes first.
    expect(placeOf('iOS push tokens')).toBeGreaterThan(placeOf('Wire the channel shim'));

    const push = sessions.find((s) => s.session_id === 'ses-push')!;
    act(() => useSessions.getState().upsert({ ...push, updated_at: Date.now() }));

    expect(placeOf('iOS push tokens')).toBeLessThan(placeOf('Wire the channel shim'));
  });
});
