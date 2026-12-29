/**
 * The Sessions page renders the grouping rule: one collapsible group per
 * device, that device's active rows, then its own collapsed Archive, with an
 * agent filter shared with the chat sidebar. Its rows are the sidebar's
 * (`tests/session-line.test.tsx`), with the path and Close beside.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import type * as ActivityLineModule from '../src/features/sessions/activityLine';
import { SessionsPage } from '../src/features/sessions/SessionsPage';
import { useDevices } from '../src/stores/devices';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { en, stringTables, strings } from '../src/strings';
import { devices, sessions } from '../mock/fixtures';
import { labelled } from './choice';
import { phoneWidth } from './phoneWidth';
import { RequestError } from '../src/lib/ws';
import type { Device, Session } from '../src/protocol/types';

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

/** A paired device with nothing on it at all. */
const quietDevice: Device = {
  device_id: 'dev-quiet',
  name: 'quiet-box',
  platform: 'linux',
  hostname: 'quiet-box',
  arch: 'x86_64',
  client_version: '0.1.0',
  online: true,
  last_seen: Date.now(),
  created_at: 0,
  latency_ms: 30,
  agents: [],
};

const MAC = 'mac-studio-office';
const CI = 'ci-runner-01';

const index = (list: Session[]): Record<string, Session> =>
  Object.fromEntries(list.map((s) => [keyOf(s), s]));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

beforeEach(() => {
  drawn.mockClear();
  useDevices.setState({ devices: [...devices, quietDevice], loaded: true, error: null });
  useSessions.setState({
    sessions: index(sessions),
    loaded: true,
    agentFilter: null,
    statusFilter: 'all',
  });
  useSettings.setState({ collapsedDevices: [], archiveExpanded: [] });
});

/** A request for a list that the gateway does not answer. */
const never = () => new Promise<void>(() => undefined);

const renderPage = () =>
  render(
    <MemoryRouter>
      <SessionsPage />
    </MemoryRouter>,
  );

/** The header of a device's group; the device filter names a device it is on too. */
const deviceHeader = (name: string): HTMLElement => {
  const header = screen
    .getAllByRole('button', { name: new RegExp(name) })
    .find((button) => button.closest('.session-group') !== null);
  if (!header) throw new Error(`no group header names ${name}`);
  return header;
};

/** The titles of the rows `selector` holds, in the order they are drawn. */
const titlesIn = (selector: string): string[] =>
  [...document.querySelectorAll(`${selector} .session-item-title`)].map((el) => el.textContent ?? '');

const rowTitles = (): string[] => titlesIn('.session-item');
/** Those under each device's own header, and those under its Archive's. */
const activeTitles = (): string[] => titlesIn('.device-head + ul');
const archiveTitles = (): string[] => titlesIn('.archive-head + ul');

/** One rendered row, by the title it prints. */
const rowFor = (title: string): HTMLElement => {
  const row = screen.getByText(title).closest<HTMLElement>('.session-item');
  if (!row) throw new Error(`no row for ${title}`);
  return row;
};

/** The button that opens a row's session. */
const openerOf = (title: string): HTMLElement =>
  within(rowFor(title)).getByRole('button', { name: new RegExp(title) });

/** The ring round the agent's mark on one row, by the row's title. */
const ringOf = (title: string): string | undefined =>
  rowFor(title).querySelector<HTMLElement>('.agent-disc')?.dataset.ring;

describe('SessionsPage grouping', () => {
  it('prints each device name exactly as the device reports it', () => {
    renderPage();

    expect(screen.getByText(MAC)).toBeInTheDocument();
    expect(screen.getByText(CI)).toBeInTheDocument();
  });

  it('renders no group for a device with nothing on it', () => {
    renderPage();

    expect(screen.queryByText(quietDevice.name)).not.toBeInTheDocument();
  });

  it('offers no global archive toggle', () => {
    renderPage();

    expect(screen.queryByRole('button', { name: /archived/i })).not.toBeInTheDocument();
  });

  it('collapses one device without touching the other, and remembers it', async () => {
    renderPage();

    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();

    await userEvent.click(deviceHeader(MAC));

    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();
    expect(screen.getByText('Add OTLP traces')).toBeInTheDocument();
    expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);

    await userEvent.click(deviceHeader(MAC));

    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();
    expect(useSettings.getState().collapsedDevices).toEqual([]);
  });

  it('keeps a device expanded by default even after another one was folded', () => {
    useSettings.setState({ collapsedDevices: ['dev-ci'] });
    renderPage();

    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();
    expect(screen.queryByText('Add OTLP traces')).not.toBeInTheDocument();
  });

  it('gives every device its own collapsed Archive', async () => {
    renderPage();

    // dev-mac: two exited sessions and one archived by hand; dev-ci: one each.
    const macArchive = screen.getByRole('button', { name: strings.sessions.archiveGroup(3) });
    const ciArchive = screen.getByRole('button', { name: strings.sessions.archiveGroup(2) });
    expect(macArchive).toHaveAttribute('aria-expanded', 'false');
    expect(ciArchive).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('Rewrite the pairing docs')).not.toBeInTheDocument();

    await userEvent.click(macArchive);

    expect(screen.getByText('Rewrite the pairing docs')).toBeInTheDocument();
    expect(screen.getByText('Sketch the pairing QR flow')).toBeInTheDocument();
    // The other device's Archive stays shut.
    expect(screen.queryByText('Drop the legacy ingest path')).not.toBeInTheDocument();
    expect(useSettings.getState().archiveExpanded).toEqual(['dev-mac']);
  });

  it('opens the Archive that a search matched, leaving the stored ids alone', async () => {
    renderPage();

    await userEvent.type(
      screen.getByLabelText(strings.sessions.searchPlaceholder),
      'pairing docs',
    );

    expect(screen.getByText('Rewrite the pairing docs')).toBeInTheDocument();
    expect(useSettings.getState().archiveExpanded).toEqual([]);
  });

  it('opens a folded device while a search matches inside it', async () => {
    useSettings.setState({ collapsedDevices: ['dev-mac'] });
    renderPage();

    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();

    const search = screen.getByLabelText(strings.sessions.searchPlaceholder);
    await userEvent.type(search, 'flaky');

    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();
    expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);

    await userEvent.clear(search);

    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();
  });

  it('names the agent of every row, which draws only its mark', () => {
    renderPage();

    expect(openerOf('Fix flaky auth test')).toHaveAccessibleName(/Claude Code/);
    expect(openerOf('Add OTLP traces')).toHaveAccessibleName(/Codex/);
  });

  /** A25: the filter is a menu, so a choice is an option inside it. */
  const pickAgent = async (name: string) => {
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.sessions.agentFilter) }));
    await userEvent.click(screen.getByRole('option', { name }));
  };

  it('filters by agent and keeps the choice in the sessions store', async () => {
    renderPage();

    await pickAgent('Codex');

    expect(useSessions.getState().agentFilter).toBe('codex');
    expect(rowTitles()).not.toContain('Fix flaky auth test');
    expect(rowTitles()).toContain('Add OTLP traces');

    await pickAgent(strings.sessions.allAgents);

    expect(useSessions.getState().agentFilter).toBeNull();
    expect(rowTitles()).toContain('Fix flaky auth test');
  });

  it('reads the agent and the device each filter is on, and marks it in its menu', async () => {
    renderPage();
    const agentFilter = () => screen.getByRole('button', { name: labelled(strings.sessions.agentFilter) });
    const deviceFilter = () => screen.getByRole('button', { name: labelled(strings.sessions.deviceFilter) });

    // The agent is drawn as its logo and name; the button reads the name.
    await pickAgent('Codex');
    expect(agentFilter()).toHaveAccessibleName('Filter by agent, Codex');

    await userEvent.click(deviceFilter());
    expect(screen.getByRole('option', { name: strings.sessions.allDevices })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await userEvent.click(screen.getByRole('option', { name: MAC }));
    expect(deviceFilter()).toHaveAccessibleName(`Filter by device, ${MAC}`);
  });

  it('hides the agent filter while there is one agent, unless it is on', () => {
    const agentFilter = () => screen.queryByRole('button', { name: labelled(strings.sessions.agentFilter) });
    useSessions.setState({ sessions: index(sessions.filter((s) => s.agent === 'claude')) });
    renderPage();
    expect(agentFilter()).toBeNull();

    // The other agent's last session went while the list was narrowed to it.
    act(() => useSessions.setState({ agentFilter: 'codex' }));
    expect(agentFilter()).toHaveAccessibleName('Filter by agent, Codex');
  });

  it('opens a filter on the choice it is on, and hands the focus back to its word', async () => {
    renderPage();
    const deviceFilter = () => screen.getByRole('button', { name: labelled(strings.sessions.deviceFilter) });
    deviceFilter().focus();

    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('option', { name: strings.sessions.allDevices })).toHaveFocus();
    await userEvent.tab();
    await userEvent.keyboard('{Enter}');

    expect(screen.queryByRole('listbox')).toBeNull();
    expect(deviceFilter()).toHaveAccessibleName(`Filter by device, ${devices[0]?.name}`);
    expect(deviceFilter()).toHaveFocus();
  });

  it.each([
    ['at the end of its word', () => undefined, '490px'],
    ['at the start of its word on a phone', phoneWidth, '600px'],
  ])("opens a filter's list %s", async (_where, setWidth, left) => {
    setWidth();
    const box = (from: number, width: number) => ({ left: from, right: from + width, width }) as DOMRect;
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function rect(this: HTMLElement) {
      return this.classList.contains('popover-panel') ? box(0, 200) : box(600, 90);
    });
    renderPage();

    await userEvent.click(screen.getByRole('button', { name: labelled(strings.sessions.deviceFilter) }));

    expect(screen.getByRole('listbox').closest('.popover-panel')).toHaveStyle({ left });
  });

  it('drops a device whose sessions the agent filter removed', async () => {
    useSessions.setState({
      sessions: index(sessions.filter((s) => s.device_id !== 'dev-ci' || s.agent === 'codex')),
    });
    renderPage();

    await pickAgent('Claude Code');

    expect(screen.getByText(MAC)).toBeInTheDocument();
    expect(screen.queryByText(CI)).not.toBeInTheDocument();
  });

  it('puts the sessions that need an answer at the top of their device', () => {
    renderPage();

    expect(rowTitles()[0]).toBe('Migrate web to Vite 6');
  });

  it('rings the sessions that work, wait for the person or failed, and no other', async () => {
    renderPage();

    expect(ringOf('Fix flaky auth test')).toBe('working');
    expect(ringOf('Migrate web to Vite 6')).toBe('waiting');
    expect(ringOf('Split the ingest migration')).toBe('waiting');
    expect(ringOf('Regenerate the API client')).toBe('failed');
    // At rest, whether a terminal still holds it or not.
    expect(ringOf('Wire the channel shim')).toBe('none');
    expect(ringOf('iOS push tokens')).toBe('none');

    await userEvent.click(screen.getByRole('button', { name: strings.sessions.archiveGroup(3) }));

    expect(ringOf('Rewrite the pairing docs')).toBe('none');
  });

  /**
   * A15: the device clears `archived` as a turn starts, and the row has to
   * leave the Archive on that one `session.updated` alone — no reload, and no
   * second frame. `upsert` is exactly what the socket handler calls.
   */
  it('moves a resumed session from the Archive to the Active rows (A15)', async () => {
    renderPage();
    await userEvent.click(screen.getByRole('button', { name: strings.sessions.archiveGroup(3) }));

    expect(archiveTitles()).toContain('Sketch the pairing QR flow');
    expect(activeTitles()).not.toContain('Sketch the pairing QR flow');

    const revived = useSessions.getState().sessions['dev-mac/ses-archived-mac']!;
    act(() =>
      useSessions
        .getState()
        .upsert({ ...revived, archived: false, control: 'terminal', state: 'running' }),
    );

    expect(activeTitles()).toContain('Sketch the pairing QR flow');
    expect(archiveTitles()).not.toContain('Sketch the pairing QR flow');
    // Only this device's Archive is open, and it is one row shorter.
    expect(archiveTitles()).toHaveLength(2);
  });
});

it('sends New session to the page that starts one', async () => {
  render(
    <MemoryRouter initialEntries={['/sessions']}>
      <Routes>
        <Route path="/sessions" element={<SessionsPage />} />
        <Route path="/sessions/new" element={<p>the page that starts one</p>} />
      </Routes>
    </MemoryRouter>,
  );
  await userEvent.click(screen.getByRole('button', { name: strings.sessions.new }));

  expect(screen.getByText('the page that starts one')).toBeInTheDocument();
});

describe("the page's rows", () => {
  it('say where the session runs, and the whole path to a pointer that rests on them', () => {
    renderPage();

    // Written as it reads, whichever end of it is cut short.
    const path = rowFor('Fix flaky auth test').querySelector('.session-item-path bdi');
    expect(path).toHaveTextContent('~/dev/remote-control/gateway');
    expect(openerOf('Fix flaky auth test')).toHaveAttribute('title', '~/dev/remote-control/gateway');
  });

  it('open their conversation', async () => {
    render(
      <MemoryRouter initialEntries={['/sessions']}>
        <Routes>
          <Route path="/sessions" element={<SessionsPage />} />
          <Route path="/sessions/dev-mac/ses-push" element={<p>its conversation</p>} />
        </Routes>
      </MemoryRouter>,
    );
    await userEvent.click(openerOf('iOS push tokens'));

    expect(screen.getByText('its conversation')).toBeInTheDocument();
  });

  it('are drawn again one at a time while a turn runs, and none of the others', () => {
    renderPage();
    expect(drawn.mock.calls.length).toBeGreaterThan(5);
    drawn.mockClear();

    const step = { kind: 'step', tool_kind: 'read', text: 'session.py', at: Date.now() } as const;
    act(() => useSessions.getState().setActivity('dev-mac', 'ses-flaky', step));

    expect(rowFor('Fix flaky auth test')).toHaveTextContent('session.py');
    expect(new Set(drawn.mock.calls.flat())).toEqual(new Set(['ses-flaky']));
  });
});

/**
 * The filter by status, beside the search and the filter by agent, by the rule
 * of `tests/statusFilter.test.ts` and kept in the sessions store as the agent's
 * is.
 */
describe('the filter by status', () => {
  const realLoad = useSessions.getState().load;

  afterEach(() => {
    useSessions.setState({ load: realLoad });
    useSettings.setState({ language: 'en' });
  });

  const trigger = () => screen.getByRole('button', { name: labelled(strings.sessions.statusFilter) });

  const pickStatus = async (name: string) => {
    await userEvent.click(trigger());
    await userEvent.click(screen.getByRole('option', { name }));
  };

  /** The ring of every row on the page. */
  const rings = () => new Set(rowTitles().map(ringOf));

  const quiet = sessions.find((s) => s.session_id === 'ses-push') as Session;

  it('is a list of All states, Running, Waiting and Ended, with All marked', async () => {
    renderPage();
    await userEvent.click(trigger());

    const options = screen.getAllByRole('option');
    expect(options.map((o) => o.textContent)).toEqual(['All states', 'Running', 'Waiting', 'Ended']);
    expect(options.map((o) => o.getAttribute('aria-selected'))).toEqual([
      'true',
      'false',
      'false',
      'false',
    ]);
  });

  it('stands right after the search and before the agent and device filters', () => {
    renderPage();
    const toolbar = document.querySelector('.sessions-toolbar') as HTMLElement;

    expect(
      [...toolbar.querySelectorAll('input, button')].map((control) => control.getAttribute('aria-label')),
    ).toEqual([
      'Search sessions',
      'Filter by status, All states',
      'Filter by agent, All agents',
      'Filter by device, All devices',
    ]);
  });

  it('says the chosen word, stands out while it narrows the list, and reads what it filters by', async () => {
    renderPage();
    expect(trigger()).toHaveTextContent('All states');
    expect(trigger()).not.toHaveClass('chosen');

    await pickStatus('Waiting');

    expect(trigger()).toHaveTextContent('Waiting');
    expect(trigger()).toHaveAccessibleName('Filter by status, Waiting');
    expect(trigger()).toHaveClass('chosen');
  });

  it('narrows the list to the turns under way under Running, and keeps the choice in the store', async () => {
    renderPage();

    await pickStatus('Running');

    expect(useSessions.getState().statusFilter).toBe('running');
    expect(rowTitles()).toContain('Fix flaky auth test');
    expect(rowTitles()).not.toContain('Migrate web to Vite 6');
    expect(rings()).toEqual(new Set(['working']));
  });

  it('reads Waiting as the sessions that need an answer, and no turn that is done', async () => {
    renderPage();

    await pickStatus('Waiting');

    // One asks for a permission and one a question.
    expect(rowTitles().sort()).toEqual(['Migrate web to Vite 6', 'Split the ingest migration']);
    expect(rings()).toEqual(new Set(['waiting']));
  });

  it('reads Ended as every other session, and opens the Archives that hold some', async () => {
    renderPage();
    expect(screen.queryByText('Rewrite the pairing docs')).not.toBeInTheDocument();

    await pickStatus('Ended');

    // A turn that is done, one that failed and a session that was stopped.
    expect(activeTitles()).toContain('iOS push tokens');
    expect(activeTitles()).toContain('Regenerate the API client');
    expect(archiveTitles()).toContain('Rewrite the pairing docs');
    expect(rings()).toEqual(new Set(['none', 'failed']));
    // The opening is the filter's, not the reader's: nothing was stored.
    expect(useSettings.getState().archiveExpanded).toEqual([]);
  });

  it('unfolds a device the reader folded, and hands it back under All states', async () => {
    useSettings.setState({ collapsedDevices: ['dev-mac'] });
    renderPage();
    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();

    await pickStatus('Running');

    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();
    expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);

    await pickStatus(strings.sessions.allStates);

    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();
    expect(useSessions.getState().statusFilter).toBe('all');
  });

  it('combines with the agent filter', async () => {
    renderPage();

    await pickStatus('Running');
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.sessions.agentFilter) }));
    await userEvent.click(screen.getByRole('option', { name: 'Codex' }));

    expect(rowTitles()).toEqual(['Typecheck the web app']);
  });

  it('survives going into a conversation and back, because it lives in the store', async () => {
    const first = renderPage();
    await pickStatus('Running');
    first.unmount();

    renderPage();

    expect(trigger()).toHaveTextContent('Running');
    expect(rings()).toEqual(new Set(['working']));
  });

  it('says so, and how to get the list back, when the status leaves nothing', () => {
    useSessions.setState({ sessions: index([quiet]), statusFilter: 'running' });
    renderPage();

    expect(screen.getByText(strings.sessions.noStatusMatches)).toBeInTheDocument();
    expect(document.querySelector('.empty')?.textContent).toContain(strings.sessions.statusEmptyHint);
    // The filter stays, so the way back is one choice away.
    expect(trigger()).toHaveTextContent('Running');
  });

  it('answers a search before it answers the status', async () => {
    useSessions.setState({ sessions: index([quiet]), statusFilter: 'running' });
    renderPage();

    await userEvent.type(screen.getByLabelText(strings.sessions.searchPlaceholder), 'zzz');

    expect(screen.getByRole('status')).toHaveTextContent(strings.sessions.noMatches);
    expect(screen.getByRole('status')).toHaveTextContent(strings.sessions.noMatchesHint);
    expect(screen.getByRole('status')).not.toHaveTextContent(strings.sessions.statusEmptyHint);
  });

  it('does not blame the status alone while an agent filter is on too', () => {
    // The agent matches this session and the status does not: the pair left nothing.
    useSessions.setState({
      sessions: index([quiet]),
      statusFilter: 'running',
      agentFilter: quiet.agent,
    });
    renderPage();

    expect(screen.getByText(strings.sessions.noFilterMatches)).toBeInTheDocument();
    expect(document.querySelector('.empty')?.textContent).toContain(strings.sessions.filterEmptyHint);
    expect(screen.queryByText(strings.sessions.noStatusMatches)).not.toBeInTheDocument();
    expect(document.querySelector('.empty')?.textContent).not.toContain(strings.sessions.statusEmptyHint);
  });

  it('does not blame the status alone while a device filter is on too', async () => {
    useSessions.setState({ statusFilter: 'running' });
    renderPage();

    await userEvent.click(screen.getByRole('button', { name: labelled(strings.sessions.deviceFilter) }));
    await userEvent.click(screen.getByRole('option', { name: quietDevice.name }));

    expect(screen.getByText(strings.sessions.noFilterMatches)).toBeInTheDocument();
    expect(screen.queryByText(strings.sessions.noStatusMatches)).not.toBeInTheDocument();
  });

  it('keeps its own words while the status is the only filter, and answers a search first of all', async () => {
    useSessions.setState({ sessions: index([quiet]), statusFilter: 'running' });
    renderPage();

    expect(screen.getByText(strings.sessions.noStatusMatches)).toBeInTheDocument();
    expect(screen.queryByText(strings.sessions.noFilterMatches)).not.toBeInTheDocument();

    useSessions.setState({ agentFilter: quiet.agent });
    await userEvent.type(screen.getByLabelText(strings.sessions.searchPlaceholder), 'zzz');

    expect(screen.getByText(strings.sessions.noMatches)).toBeInTheDocument();
    expect(screen.queryByText(strings.sessions.noFilterMatches)).not.toBeInTheDocument();
  });

  it('says the pair of filters in Chinese too', () => {
    useSettings.setState({ language: 'zh-Hans' });
    useSessions.setState({
      sessions: index([quiet]),
      statusFilter: 'running',
      agentFilter: quiet.agent,
    });
    renderPage();

    expect(screen.getByText('没有符合这些筛选条件的会话。')).toBeInTheDocument();
    expect(document.querySelector('.empty')?.textContent).toContain('清除一个筛选条件即可查看更多会话。');
  });

  it('leaves the plain empty list as it was while no status narrows it', () => {
    useSessions.setState({ sessions: {} });
    renderPage();

    expect(screen.getByText(strings.sessions.empty)).toBeInTheDocument();
    expect(screen.queryByText(strings.sessions.noStatusMatches)).not.toBeInTheDocument();
    expect(trigger()).toHaveTextContent('All states');
  });

  it('says an agent alone left nothing in the words of a filter, not of a first session', () => {
    useSessions.setState({ sessions: index([quiet]), agentFilter: 'codex' });
    renderPage();

    expect(screen.getByRole('status')).toHaveTextContent(strings.sessions.noFilterMatches);
    expect(screen.queryByText(strings.sessions.empty)).not.toBeInTheDocument();
  });

  it('says its words in Chinese', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    renderPage();

    expect(screen.getByRole('button', { name: '按状态筛选：全部状态' })).toHaveTextContent('全部状态');
    await userEvent.click(screen.getByRole('button', { name: '按状态筛选：全部状态' }));

    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([
      '全部状态',
      '正在运行',
      '正在等待',
      '已结束',
    ]);
  });
});

/** The page opened directly is ahead of both lists, which it asks for and the socket brings as well. */
describe('before the lists have come', () => {
  it('says how to pair a computer while there is none, and nothing before both lists are read', () => {
    useSessions.setState({ sessions: {}, loaded: false, load: never });
    useDevices.setState({ devices: [], loaded: false, load: never });
    renderPage();
    expect(document.querySelector('.empty')).toBeNull();
    expect(document.querySelector('.loading')).not.toBeNull();

    act(() => useSessions.setState({ loaded: true }));
    expect(document.querySelector('.empty')).toBeNull();
    expect(document.querySelector('.loading')).not.toBeNull();

    act(() => useDevices.setState({ loaded: true }));
    expect(document.querySelector('.loading')).toBeNull();
    expect(screen.getByText(strings.devices.empty)).toBeInTheDocument();
    expect(document.querySelector('.empty')?.textContent).toContain(strings.devices.emptyHint);
  });

  it('draws no session before its computer is known, whose id and Offline it would show', () => {
    useDevices.setState({ devices: [], loaded: false, load: never });
    renderPage();
    expect(rowTitles()).toEqual([]);
    expect(document.querySelector('.session-group')).toBeNull();

    act(() => useDevices.getState().replaceAll(devices));
    expect(deviceHeader(MAC)).not.toHaveTextContent(strings.list.offline);
    expect(rowTitles()).toContain('Fix flaky auth test');
    expect(document.querySelector('.loading')).toBeNull();
  });
});

/**
 * While a search or a status is showing the groups they are open whatever the
 * user folded, so a click on a header would change nothing on screen and only
 * flip the stored choice behind their back: the headers take none, and the
 * stored folds come back as they were once the list stops revealing.
 */
describe('the group headers while the list is revealing groups', () => {
  const searchField = () => screen.getByLabelText(strings.sessions.searchPlaceholder);

  const pickStatus = async (name: string) => {
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.sessions.statusFilter) }));
    await userEvent.click(screen.getByRole('option', { name }));
  };

  /** Every device and Archive header on the page. */
  const headers = (): HTMLElement[] => [...document.querySelectorAll<HTMLElement>('.group-head')];

  it('take no click on a device while a search is showing it', async () => {
    renderPage();
    await userEvent.type(searchField(), 'flaky');

    const header = deviceHeader(MAC);
    expect(header).toHaveAttribute('aria-disabled', 'true');
    await userEvent.click(header);

    expect(useSettings.getState().collapsedDevices).toEqual([]);
    expect(header).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();
  });

  it('hand the click back once the search is cleared', async () => {
    renderPage();
    await userEvent.type(searchField(), 'flaky');
    await userEvent.click(deviceHeader(MAC));
    await userEvent.clear(searchField());

    expect(deviceHeader(MAC)).not.toHaveAttribute('aria-disabled');
    await userEvent.click(deviceHeader(MAC));

    expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);
    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();
  });

  it('take no click on an Archive that a search has opened', async () => {
    renderPage();
    await userEvent.type(searchField(), 'pairing docs');

    const archive = screen.getByRole('button', { name: strings.sessions.archiveGroup(1) });
    expect(archive).toHaveAttribute('aria-disabled', 'true');
    expect(archive).toHaveAttribute('aria-expanded', 'true');
    await userEvent.click(archive);

    expect(useSettings.getState().archiveExpanded).toEqual([]);
    expect(screen.getByText('Rewrite the pairing docs')).toBeInTheDocument();
  });

  it('take no click while a status is showing the groups', async () => {
    renderPage();
    await pickStatus('Ended');

    expect(headers().length).toBeGreaterThan(0);
    for (const header of headers()) {
      expect(header).toHaveAttribute('aria-disabled', 'true');
      await userEvent.click(header);
    }

    expect(useSettings.getState().collapsedDevices).toEqual([]);
    expect(useSettings.getState().archiveExpanded).toEqual([]);
    expect(archiveTitles()).toContain('Rewrite the pairing docs');
  });

  it('leave a folded device folded in the store while a status is unfolding it', async () => {
    useSettings.setState({ collapsedDevices: ['dev-mac'] });
    renderPage();
    await pickStatus('Running');

    await userEvent.click(deviceHeader(MAC));

    expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);
    expect(screen.getByText('Fix flaky auth test')).toBeInTheDocument();

    await pickStatus(strings.sessions.allStates);

    expect(deviceHeader(MAC)).not.toHaveAttribute('aria-disabled');
    expect(screen.queryByText('Fix flaky auth test')).not.toBeInTheDocument();
  });

  it('stay live while nothing but an agent or a device narrows the list', async () => {
    renderPage();
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.sessions.agentFilter) }));
    await userEvent.click(screen.getByRole('option', { name: 'Codex' }));

    expect(headers().some((header) => header.hasAttribute('aria-disabled'))).toBe(false);
    await userEvent.click(deviceHeader(MAC));
    expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);
    await userEvent.click(deviceHeader(MAC));

    await userEvent.click(screen.getByRole('button', { name: labelled(strings.sessions.deviceFilter) }));
    await userEvent.click(screen.getByRole('option', { name: MAC }));

    expect(headers().some((header) => header.hasAttribute('aria-disabled'))).toBe(false);
    await userEvent.click(deviceHeader(MAC));
    expect(useSettings.getState().collapsedDevices).toEqual(['dev-mac']);
  });

  it('still open and close an Archive when nothing is revealing it', async () => {
    renderPage();
    const archive = screen.getByRole('button', { name: strings.sessions.archiveGroup(3) });

    expect(archive).not.toHaveAttribute('aria-disabled');
    await userEvent.click(archive);

    expect(useSettings.getState().archiveExpanded).toEqual(['dev-mac']);
  });
});

/**
 * `docs/DESIGN.md` § "Close, then the Archive" (A39): the row action is Close,
 * not Archive; it ends the session and the row lands in the Archive. It is
 * offered on exactly one kind of row, it asks first only while the agent is
 * working, and there is no unarchive anywhere.
 */
describe('the close action', () => {
  const realClose = useSessions.getState().close;

  afterEach(() => {
    useSessions.setState({ close: realClose });
    useSettings.setState({ language: 'en' });
  });

  const closeIn = (title: string) =>
    within(rowFor(title)).queryByRole('button', { name: strings.sessions.close });

  const dialog = () => screen.getByRole('dialog');

  const buttonIn = (parent: HTMLElement, name: string) =>
    within(parent).getByRole('button', { name });

  /**
   * The store's own `close` stands in for the device: the reply it applies is
   * the session archived, unowned and stopped, which is what A39 promises.
   */
  const record = (): string[] => {
    const closed: string[] = [];
    useSessions.setState({
      close: async (session) => {
        closed.push(session.session_id);
        useSessions.getState().upsert({
          ...session,
          archived: true,
          control: 'none',
          state: 'stopped',
          state_detail: null,
        });
      },
    });
    return closed;
  };

  it('offers it on a session the device drives', () => {
    renderPage();
    expect(closeIn('iOS push tokens')).toBeInTheDocument();
  });

  it('offers nothing on a row a terminal holds when its agent cannot be quit there', () => {
    renderPage();
    // `terminal` on the CI runner, whose client predates A61: the terminal
    // owns the row until it exits.
    expect(closeIn('Nightly perf sweep')).toBeNull();
    expect(closeIn('Bisect the ingest regression')).toBeNull();
  });

  it('offers nothing on a row already in the Archive', async () => {
    renderPage();
    await userEvent.click(screen.getByRole('button', { name: strings.sessions.archiveGroup(3) }));

    // Hand-archived, and an exited session the CLI let go of.
    expect(closeIn('Sketch the pairing QR flow')).toBeNull();
    expect(closeIn('Rewrite the pairing docs')).toBeNull();
    expect(screen.queryByRole('button', { name: /unarchive/i })).not.toBeInTheDocument();
  });

  it('closes an idle session on the tap, without asking', async () => {
    const closed = record();
    renderPage();
    const button = closeIn('iOS push tokens');
    if (!button) throw new Error('the action should be offered');

    await userEvent.click(button);

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(closed).toEqual(['ses-push']);
  });

  it('asks before closing a working session, and sends nothing on Cancel', async () => {
    const closed = record();
    renderPage();
    const button = closeIn('Fix flaky auth test');
    if (!button) throw new Error('the action should be offered');

    await userEvent.click(button);

    expect(within(dialog()).getByText(strings.sessions.closeTitle)).toBeInTheDocument();
    expect(within(dialog()).getByText(strings.sessions.closeBody)).toBeInTheDocument();

    await userEvent.click(buttonIn(dialog(), strings.common.cancel));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(closed).toEqual([]);
    expect(activeTitles()).toContain('Fix flaky auth test');
  });

  it('sends one close on the answer, and the row lands in the Archive', async () => {
    const closed = record();
    renderPage();
    const button = closeIn('Fix flaky auth test');
    if (!button) throw new Error('the action should be offered');

    await userEvent.click(button);
    await userEvent.click(buttonIn(dialog(), strings.sessions.close));

    expect(closed).toEqual(['ses-flaky']);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(activeTitles()).not.toContain('Fix flaky auth test');

    // One row more in the device's own Archive, and gone quiet.
    await userEvent.click(screen.getByRole('button', { name: strings.sessions.archiveGroup(4) }));
    expect(archiveTitles()).toContain('Fix flaky auth test');
    expect(ringOf('Fix flaky auth test')).toBe('none');
    expect(closeIn('Fix flaky auth test')).toBeNull();
  });

  it('says why an idle session it closed at once is still there, when the device refused', async () => {
    useSessions.setState({
      close: async () => {
        throw new RequestError({ code: 'conflict', message: 'the device said no' });
      },
    });
    renderPage();
    const button = closeIn('iOS push tokens');
    if (!button) throw new Error('the action should be offered');

    await userEvent.click(button);

    expect(await within(dialog()).findByRole('alert')).toHaveTextContent(strings.sessions.busy);
    expect(activeTitles()).toContain('iOS push tokens');
  });

  it('says Close on the button', () => {
    renderPage();
    expect(closeIn('iOS push tokens')).toHaveAttribute('title', 'Close');
  });

  it('says 关闭 in Chinese, on the button and in the question', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    renderPage();
    const button = closeIn('Fix flaky auth test');
    if (!button) throw new Error('the action should be offered');
    expect(button).toHaveAttribute('title', '关闭');

    await userEvent.click(button);

    expect(within(dialog()).getByText('关闭此会话？')).toBeInTheDocument();
    expect(within(dialog()).getByText('Agent 仍在工作，未完成的部分会丢失。')).toBeInTheDocument();
  });

  it('leaves the word Archive to the group caption alone', () => {
    renderPage();

    expect(screen.queryByRole('button', { name: 'Archive' })).not.toBeInTheDocument();
    expect(Object.keys(en.sessions)).not.toContain('archive');
    expect(Object.keys(stringTables['zh-Hans'].sessions)).not.toContain('archive');
    expect(screen.getByRole('button', { name: strings.sessions.archiveGroup(3) })).toBeInTheDocument();
  });
});

/**
 * A61 (`docs/DESIGN.md` § "Close, then the Archive"): a row a terminal holds
 * offers Close exactly when its agent lists `close_terminal` on a device that
 * is online, always asks first — naming the agent and the device, and adding
 * A39's sentence while the agent works — and says in the app's own words why
 * the device refused.
 */
describe('closing a session a terminal holds', () => {
  const realClose = useSessions.getState().close;

  afterEach(() => {
    useSessions.setState({ close: realClose });
    useSettings.setState({ language: 'en' });
  });

  const closeIn = (title: string) =>
    within(rowFor(title)).queryByRole('button', { name: strings.sessions.close });

  const dialog = () => screen.getByRole('dialog');

  /** Opens the question on a row and hands back the dialog. */
  async function ask(title: string): Promise<HTMLElement> {
    const button = closeIn(title);
    if (!button) throw new Error(`no Close on ${title}`);
    await userEvent.click(button);
    return dialog();
  }

  /** The device answers every Close with the session closed, unowned and stopped. */
  const closes = (): string[] => {
    const closed: string[] = [];
    useSessions.setState({
      close: async (session) => {
        closed.push(session.session_id);
        useSessions.getState().upsert({
          ...session,
          archived: true,
          control: 'none',
          state: 'stopped',
          state_detail: null,
        });
      },
    });
    return closed;
  };

  /** The device refuses every Close with this code. */
  const refuses = (code: string) =>
    useSessions.setState({
      close: async () => {
        throw new RequestError({ code, message: 'the device said no' });
      },
    });

  const terminalSentence = (device = MAC) =>
    strings.sessions.closeTerminalBody('Claude Code', device);

  it('offers it on terminal and shared rows whose agent lists close_terminal', () => {
    renderPage();
    expect(closeIn('Refactor relay routing')).toBeInTheDocument();
    expect(closeIn('Wire the channel shim')).toBeInTheDocument();
    expect(closeIn('Typecheck the web app')).toBeInTheDocument();
  });

  it('offers none while the device is offline', () => {
    useDevices.setState({
      devices: devices.map((d) => (d.device_id === 'dev-mac' ? { ...d, online: false } : d)),
    });
    renderPage();
    expect(closeIn('Refactor relay routing')).toBeNull();
    expect(closeIn('Wire the channel shim')).toBeNull();
    // A session the device drives keeps A39's Close, as before.
    expect(closeIn('iOS push tokens')).toBeInTheDocument();
  });

  it('reads the capability and never the version', () => {
    useDevices.setState({
      devices: devices.map((d) => (d.device_id === 'dev-ci' ? { ...d, client_version: '9.9.9' } : d)),
    });
    renderPage();
    expect(closeIn('Nightly perf sweep')).toBeNull();
  });

  it('offers none on a row in the Archive', async () => {
    useSessions.setState({
      sessions: index(
        sessions.map((s) => (s.session_id === 'ses-shared' ? { ...s, archived: true } : s)),
      ),
    });
    renderPage();
    await userEvent.click(screen.getByRole('button', { name: strings.sessions.archiveGroup(4) }));
    expect(closeIn('Wire the channel shim')).toBeNull();
  });

  it('asks first on an idle row, naming the agent and the device', async () => {
    const closed = closes();
    renderPage();

    const asked = await ask('Wire the channel shim');

    expect(within(asked).getByText(strings.sessions.closeTitle)).toBeInTheDocument();
    expect(within(asked).getByText(terminalSentence())).toBeInTheDocument();
    expect(terminalSentence()).toBe(
      'This also quits Claude Code in its terminal on mac-studio-office. Anything typed there and not sent is lost.',
    );
    // Idle: nothing the agent has not finished.
    expect(within(asked).queryByText(strings.sessions.closeBody)).toBeNull();
    expect(closed).toEqual([]);
  });

  it('adds that the agent is still working while it is', async () => {
    renderPage();
    const asked = await ask('Refactor relay routing');
    expect(within(asked).getByText(terminalSentence())).toBeInTheDocument();
    expect(within(asked).getByText(strings.sessions.closeBody)).toBeInTheDocument();
  });

  it('names another agent by the name the app draws', async () => {
    renderPage();
    const asked = await ask('Typecheck the web app');
    expect(
      within(asked).getByText(strings.sessions.closeTerminalBody('Codex', MAC)),
    ).toBeInTheDocument();
  });

  it('sends nothing on Cancel', async () => {
    const closed = closes();
    renderPage();
    const asked = await ask('Wire the channel shim');

    await userEvent.click(within(asked).getByRole('button', { name: strings.common.cancel }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(closed).toEqual([]);
  });

  it('closes on Close, and the row lands in the Archive', async () => {
    const closed = closes();
    renderPage();
    const asked = await ask('Wire the channel shim');

    await userEvent.click(within(asked).getByRole('button', { name: strings.sessions.close }));

    expect(closed).toEqual(['ses-shared']);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(activeTitles()).not.toContain('Wire the channel shim');
    await userEvent.click(screen.getByRole('button', { name: strings.sessions.archiveGroup(4) }));
    expect(archiveTitles()).toContain('Wire the channel shim');
  });

  it.each([
    ['unsupported', () => strings.sessions.closeUnsupported],
    ['conflict', () => strings.sessions.busy],
    ['device_offline', () => strings.errors.deviceOffline],
    ['timeout', () => strings.errors.timeout],
  ])('says why when the device answers %s, and stays open', async (code, line) => {
    refuses(code);
    renderPage();
    const asked = await ask('Wire the channel shim');

    await userEvent.click(within(asked).getByRole('button', { name: strings.sessions.close }));

    expect(await within(dialog()).findByRole('alert')).toHaveTextContent(line());
    expect(activeTitles()).toContain('Wire the channel shim');
  });

  it('says it in Chinese', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    refuses('unsupported');
    renderPage();
    const asked = await ask('Refactor relay routing');

    expect(within(asked).getByText('关闭此会话？')).toBeInTheDocument();
    expect(
      within(asked).getByText(
        'Claude Code 在 mac-studio-office 终端里的进程也会退出，终端里尚未发送的内容会丢失。',
      ),
    ).toBeInTheDocument();
    expect(within(asked).getByText('Agent 仍在工作，未完成的部分会丢失。')).toBeInTheDocument();
    expect(within(asked).getByRole('button', { name: '取消' })).toBeInTheDocument();

    await userEvent.click(within(asked).getByRole('button', { name: '关闭' }));
    expect(await within(dialog()).findByRole('alert')).toHaveTextContent(
      '这个会话无法从这里关闭，请在它的终端里关闭。',
    );
  });
});

/**
 * `docs/DESIGN.md` § "Session lists": a thread the agent has not named yet
 * arrives with an empty `title`, and the row still carries a name in the
 * title's own type — including under a search for those words.
 */
describe('a session with no title', () => {
  const untitled: Session = {
    ...sessions[0]!,
    session_id: 'ses-untitled',
    device_id: 'dev-mac',
    title: '',
    cwd: '/Users/me/dev/remote-control/web',
    state: 'idle',
    turn: null,
    todos: null,
    usage: null,
  };

  const withUntitled = () =>
    useSessions.setState({ sessions: index([...sessions, untitled]) });

  it('names the row "Untitled session"', () => {
    withUntitled();
    renderPage();

    expect(activeTitles()).toContain(strings.sessions.untitled);
  });

  it('leaves every titled row as the device reported it', () => {
    withUntitled();
    renderPage();

    expect(activeTitles()).toContain('Fix flaky auth test');
    expect(rowTitles().filter((t) => t === strings.sessions.untitled)).toHaveLength(1);
  });

  it('is found by a search for those words', async () => {
    withUntitled();
    renderPage();

    await userEvent.type(screen.getByLabelText(strings.sessions.searchPlaceholder), 'untitled');

    expect(rowTitles()).toEqual([strings.sessions.untitled]);
  });
});
