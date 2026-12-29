/**
 * The new-session page (`features/sessions/start`): which computer and which
 * agent take the session, the composer its first message is written in, and
 * where a start leads. The folder has a file of its own.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent, codexAgent, devices, piAgent } from '../mock/fixtures';
import { StartForm } from '../src/features/sessions/start/StartForm';
import { RequestError } from '../src/lib/ws';
import type { AgentInfo, WireError } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { draftOf, useDrafts } from '../src/stores/drafts';
import { useSettings } from '../src/stores/settings';
import { NEW_SESSION, useStart } from '../src/stores/start';
import { strings } from '../src/strings';
import { labelled } from './choice';
import { fixturesAvailable, readFixture } from './fixtures';
import { olderComputers } from './olderComputers';
import {
  address,
  answering,
  begin,
  computer,
  field,
  folder,
  freshTab,
  madeOf,
  openStart,
  settled,
} from './startPage';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const asked = (type: string) =>
  rpcMock.mock.calls.filter(([name]) => name === type).map(([, params]) => params as Record<string, unknown>);
const agentPill = (name: string) => screen.getByRole('radio', { name });

beforeEach(() => {
  rpcMock.mockReset();
  rpcMock.mockImplementation(answering());
  freshTab();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('the computer', () => {
  it('is the one the address names, said in the sentence with its folder', async () => {
    openStart('/sessions/new?device=dev-ci');
    await settled();

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(strings.start.title);
    expect(computer()).toHaveAccessibleName('Choose a computer, ci-runner-01, online');
    expect(folder()).toHaveAccessibleName('Folder, ~/builds/api');
  });

  it.each([
    ['names none', '/sessions/new'],
    ['names one that is not there', '/sessions/new?device=dev-gone'],
    ['names one that is offline', '/sessions/new?device=dev-mac'],
  ])('is the first one online when the address %s, and the address then names it', async (_what, at) => {
    useDevices.setState({
      devices: devices.map((d) => (d.device_id === 'dev-mac' ? { ...d, online: false } : d)),
    });
    openStart(at);
    await settled();

    expect(computer()).toHaveTextContent('ci-runner-01');
    expect(address()).toBe('/sessions/new?device=dev-ci');
  });

  it('is changed from a list of the ones online, which marks the one it is on', async () => {
    openStart();
    await settled();
    expect(computer()).toHaveAttribute('aria-haspopup', 'listbox');

    await userEvent.click(computer());
    const rows = screen.getAllByRole('option');
    expect(rows.map((row) => row.getAttribute('aria-selected'))).toEqual(['true', 'false']);
    expect(rows[0]).toHaveTextContent('mac-studio-office');
    expect(rows[0]).toHaveFocus();

    await userEvent.click(rows[1]!);
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(computer()).toHaveAccessibleName('Choose a computer, ci-runner-01, online');
    expect(computer()).toHaveFocus();
    expect(address()).toBe('/sessions/new?device=dev-ci');
    await waitFor(() => expect(folder()).toHaveTextContent('~/builds/api'));
  });

  it('lists no computer that is offline', async () => {
    useDevices.setState({ devices: devices.map((d) => ({ ...d, online: d.device_id === 'dev-mac' })) });
    openStart();
    await settled();
    await userEvent.click(computer());

    expect(screen.getAllByRole('option')).toHaveLength(1);
  });

  it('changes nothing when it is picked again, and starts over when another is', async () => {
    openStart();
    await settled();
    // The folder is looked at a moment later: by then nothing more is on its way.
    await waitFor(() => expect(asked('device.git')).toHaveLength(1), { timeout: 3_000 });
    await userEvent.click(agentPill('Codex'));
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) }));
    await userEvent.click(screen.getByRole('option', { name: /Never ask/ }));
    const listings = asked('device.dirs').length;

    await userEvent.click(computer());
    await userEvent.click(screen.getByRole('option', { name: /mac-studio-office/ }));
    expect(agentPill('Codex')).toBeChecked();
    expect(useStart.getState().choices.options).toEqual({ permission_mode: 'never' });
    expect(asked('device.dirs')).toHaveLength(listings);

    await userEvent.click(computer());
    await userEvent.click(screen.getByRole('option', { name: /ci-runner-01/ }));
    expect(useStart.getState().choices).toMatchObject({ options: {}, folder: null });
    expect(asked('device.dirs')).toContainEqual({ device_id: 'dev-ci' });
  });

  it('stays the one it was when it goes offline, and says so', async () => {
    openStart();
    await settled();
    await userEvent.type(field(), 'fix the build');

    act(() =>
      useDevices.setState({
        devices: devices.map((d) => (d.device_id === 'dev-mac' ? { ...d, online: false } : d)),
      }),
    );

    expect(computer()).toHaveTextContent('mac-studio-office');
    expect(screen.getByText(strings.steps.offline('mac-studio-office'))).toBeInTheDocument();
    expect(begin()).toBeDisabled();
    expect(field()).toHaveValue('fix the build');
    fireEvent.keyDown(field(), { key: 'Enter' });
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(asked('session.create')).toHaveLength(0);
  });

  it('is read in the interface language', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    try {
      openStart();
      expect(await screen.findByRole('button', { name: '选择电脑：mac-studio-office，在线' })).toBeInTheDocument();
    } finally {
      useSettings.setState({ language: 'en' });
    }
  });

  it('gives an open list its own Escape, and keeps the choice and the focus', async () => {
    openStart();
    await settled();
    await userEvent.click(computer());
    await userEvent.keyboard('{Escape}');

    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(computer()).toHaveFocus();
    expect(computer()).toHaveTextContent('mac-studio-office');
  });
});

describe('no computer to start on', () => {
  it('says so, and opens the way to add one', async () => {
    useDevices.setState({ devices: devices.map((d) => ({ ...d, online: false })) });
    openStart();

    expect(screen.getByText(strings.start.noDevice)).toBeInTheDocument();
    expect(screen.queryByRole('textbox', { name: strings.start.placeholder })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: strings.devices.add }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('says nothing before the list of computers is there, and takes one that comes online', async () => {
    useDevices.setState({ devices: [], loaded: false });
    openStart('/sessions/new');
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
    expect(screen.queryByText(strings.start.noDevice)).not.toBeInTheDocument();
    expect(document.querySelector('.loading')).not.toBeNull();

    act(() => useDevices.setState({ devices: [], loaded: true }));
    expect(screen.getByText(strings.start.noDevice)).toBeInTheDocument();
    expect(document.querySelector('.loading')).toBeNull();

    act(() => useDevices.setState({ devices }));
    await settled();
    expect(computer()).toHaveTextContent('mac-studio-office');
  });
});

describe('the agents', () => {
  it('are the five the computer has, each by its mark and its name, the first one chosen', async () => {
    openStart();
    await settled();
    const row = screen.getByRole('radiogroup', { name: strings.newSession.agent });

    expect(within(row).getAllByRole('radio').map((radio) => radio.closest('label')?.textContent)).toEqual([
      'Claude Code',
      'Codex',
      'Grok Build',
      'pi',
      'Antigravity',
    ]);
    expect([...row.querySelectorAll('svg.agent-logo')].map((logo) => logo.getAttribute('data-agent'))).toEqual([
      'claude',
      'codex',
      'grok',
      'pi',
      'antigravity',
    ]);
    expect(agentPill('Claude Code')).toBeChecked();
  });

  it('keep what is written and go back to their own defaults when another is picked', async () => {
    openStart();
    await settled();
    await userEvent.type(field(), 'fix the build');
    await act(async () =>
      useDrafts.getState().addAttachments(NEW_SESSION, [
        { name: 'log.txt', mime: 'text/plain', data_base64: 'aGk=', size: 2 },
      ]),
    );
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) }));
    await userEvent.click(screen.getByRole('option', { name: /Plan/ }));
    expect(useStart.getState().choices.options.permission_mode).toBe('plan');

    await userEvent.click(agentPill('pi'));

    expect(field()).toHaveValue('fix the build');
    expect(screen.getByText(/log/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) })).toHaveTextContent(
      'Ask when needed',
    );
    await userEvent.click(agentPill('Claude Code'));
    expect(
      screen.getByRole('button', { name: labelled(strings.composer.permissionMode) }),
    ).not.toHaveTextContent('Plan');
  });

  it('cannot be one that is not installed there, which says so', async () => {
    const agents = [{ ...claudeAgent, available: false }, codexAgent];
    useDevices.setState({ devices: [{ ...devices[0]!, agents }] });
    openStart();
    await settled();

    const absent = agentPill(`Claude Code${strings.start.notInstalled}`);
    expect(absent).toBeDisabled();
    expect(absent.closest('label')).toHaveAttribute('title', strings.start.notInstalled);
    // The first one that can take the session is chosen for the person.
    expect(agentPill('Codex')).toBeChecked();
    await userEvent.click(absent);
    expect(agentPill('Codex')).toBeChecked();
  });

  it('start with nothing where none is installed', async () => {
    useDevices.setState({ devices: [{ ...devices[0]!, agents: [{ ...claudeAgent, available: false }] }] });
    openStart();
    await settled();

    expect(begin()).toBeDisabled();
  });

  it("have the lists of the one that is chosen, on its defaults: Antigravity's (A64)", async () => {
    openStart();
    await settled();
    await userEvent.click(agentPill('Antigravity'));

    const mode = screen.getByRole('button', { name: labelled(strings.composer.permissionMode) });
    const model = screen.getByRole('button', { name: labelled(strings.composer.modelCard) });
    expect(mode).toHaveTextContent('Default');
    expect(model).toHaveTextContent('Gemini 4 Neon · High');
    // agy offers no speed tier.
    await userEvent.click(model);
    expect(
      screen.queryByRole('button', { name: strings.composer.speed(strings.composer.speedStandard) }),
    ).not.toBeInTheDocument();
  });

  it('have the settings their computer lists for them, and no others', async () => {
    const sparse: AgentInfo = {
      ...piAgent,
      agent: 'aider',
      models: [{ id: 'auto', label: 'Auto' }],
      default_model: 'auto',
      efforts: [],
      default_effort: null,
      permission_modes: [],
      default_permission_mode: null,
    };
    useDevices.setState({ devices: [{ ...devices[0]!, agents: [sparse] }] });
    openStart();
    await settled();

    expect(
      screen.queryByRole('button', { name: labelled(strings.composer.permissionMode) }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: labelled(strings.composer.modelCard) })).toHaveTextContent('Auto');
    // Nobody knows the id, so the pill marks it with its own first letter.
    expect(document.querySelector('.start-agents .agent-logo')).toHaveTextContent('A');
  });
});

describe('what a start asks for', () => {
  it("is the agent's own defaults where nothing was chosen", async () => {
    openStart();
    await settled();
    await userEvent.click(agentPill('pi'));
    await userEvent.click(begin());

    await waitFor(() => expect(asked('session.create')).toHaveLength(1));
    expect(asked('session.create')[0]).toEqual({
      device_id: 'dev-mac',
      agent: 'pi',
      cwd: '/Users/me/dev/gateway',
      model: piAgent.default_model,
      effort: 'medium',
      permission_mode: 'on-request',
    });
  });

  it('is what was chosen in the box, the faster tier included', async () => {
    openStart();
    await settled();
    await userEvent.click(agentPill('Codex'));
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) }));
    await userEvent.click(screen.getByRole('option', { name: /Never ask/ }));
    await userEvent.click(screen.getByRole('button', { name: labelled(strings.composer.modelCard) }));
    await userEvent.click(
      screen.getByRole('button', { name: strings.composer.speed(strings.composer.speedStandard) }),
    );
    await userEvent.click(begin());

    await waitFor(() => expect(asked('session.create')).toHaveLength(1));
    expect(asked('session.create')[0]).toMatchObject({
      agent: 'codex',
      model: codexAgent.default_model,
      effort: codexAgent.default_effort,
      permission_mode: 'never',
      speed: 'priority',
    });
  });
});

describe('the box', () => {
  it('has the caret when the page opens, and is given it again by New session in the sidebar', async () => {
    openStart();
    expect(field()).toHaveFocus();

    act(() => field().blur());
    await userEvent.click(screen.getByRole('button', { name: strings.chat.newSession }));
    expect(field()).toHaveFocus();
  });

  it('leaves the keys of a phone down', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: query === '(pointer: coarse)',
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    try {
      openStart();
      expect(field()).not.toHaveFocus();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('starts on Enter, and breaks the line on Shift and Enter', async () => {
    openStart();
    await settled();
    await userEvent.type(field(), 'fix{Shift>}{Enter}{/Shift}it');
    expect(field()).toHaveValue('fix\nit');
    expect(asked('session.create')).toHaveLength(0);

    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(asked('session.create')).toHaveLength(1));
    await waitFor(() => expect(asked('session.send')[0]).toMatchObject({ text: 'fix\nit' }));
  });

  it.each(['Meta', 'Control'])('starts on %s and Enter, wherever on the page the focus is', async (key) => {
    openStart();
    await settled();
    act(() => folder().focus());
    await userEvent.keyboard(`{${key}>}{Enter}{/${key}}`);

    await waitFor(() => expect(asked('session.create')).toHaveLength(1));
  });

  it('leaves Enter to an input method that is composing', async () => {
    openStart();
    await settled();
    await userEvent.type(field(), 'ni');
    fireEvent.compositionStart(field());
    fireEvent.keyDown(field(), { key: 'Enter', keyCode: 229, isComposing: true });
    fireEvent.keyDown(field(), { key: 'Enter', keyCode: 229, isComposing: true, metaKey: true });
    // WebKit: the key comes first, and only then the end of the composition it confirmed.
    fireEvent.compositionEnd(field());
    fireEvent.keyDown(field(), { key: 'Enter' });
    await new Promise((resolve) => setTimeout(resolve, 100));

    expect(asked('session.create')).toHaveLength(0);
  });

  it('starts nothing for a key that is held down', async () => {
    openStart();
    await settled();
    fireEvent.keyDown(field(), { key: 'Enter', repeat: true });
    fireEvent.keyDown(field(), { key: 'Enter', repeat: true, metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 100));

    expect(asked('session.create')).toHaveLength(0);
  });

  it('takes files that are pasted, and says why an older computer does not take one', async () => {
    useDevices.setState({ devices: olderComputers });
    openStart();
    await settled();
    const paste = (...files: File[]) => fireEvent.paste(field(), { clipboardData: { files } });
    paste(new File(['hi'], 'trace.txt', { type: 'text/plain' }));
    expect(await screen.findByText('trace.txt')).toBeInTheDocument();

    paste(new File([new Uint8Array(40 * 1024 * 1024)], 'huge.bin'));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('huge.bin');
    await userEvent.click(within(alert).getByRole('button', { name: strings.common.dismiss }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /trace\.txt/ }));
    expect(screen.queryByText('trace.txt')).not.toBeInTheDocument();
  });
});

describe('a start', () => {
  it('opens the session with its first message, in the place of the page', async () => {
    openStart('/sessions/new?device=dev-mac', '/devices');
    await settled();
    await userEvent.type(field(), 'fix the build{Enter}');

    await waitFor(() => expect(address()).toBe('/sessions/dev-mac/ses-new'));
    expect(asked('session.send')).toEqual([
      { session_id: 'ses-new', text: 'fix the build', mode: 'auto' },
    ]);
    expect(useChat.getState().sessions['dev-mac/ses-new']?.timeline.optimistic).toHaveLength(1);
    // Going back is going back to what was open before, not to a page that has done its work.
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    expect(address()).toBe('/devices');
  });

  it('may carry nothing, and then only opens the session', async () => {
    openStart();
    await settled();
    await userEvent.click(begin());

    await waitFor(() => expect(address()).toBe('/sessions/dev-mac/ses-new'));
    expect(asked('session.send')).toHaveLength(0);
  });

  it('is one start, however often it is asked for before the answer', async () => {
    let answer: (value: unknown) => void = () => undefined;
    rpcMock.mockImplementation(
      answering({ 'session.create': () => new Promise((resolve) => (answer = resolve)) }),
    );
    openStart();
    await settled();
    await userEvent.type(field(), 'fix the build');
    const button = begin();
    await userEvent.dblClick(button);
    await userEvent.type(field(), '{Enter}{Enter}');
    await userEvent.click(button);
    await new Promise((resolve) => setTimeout(resolve, 100));

    expect(asked('session.create')).toHaveLength(1);
    // Everything holds still meanwhile, and the button says what it is doing.
    expect(button).toHaveAccessibleName(strings.start.beginning);
    expect(field()).toHaveValue('fix the build');
    expect(field()).toHaveAttribute('readonly');
    expect(agentPill('Codex')).toBeDisabled();
    expect(computer()).toBeDisabled();

    answer({ session: madeOf(asked('session.create')[0]!) });
    await waitFor(() => expect(address()).toBe('/sessions/dev-mac/ses-new'));
    expect(asked('session.create')).toHaveLength(1);
    expect(asked('session.send')).toHaveLength(1);
  });

  it('that the computer refuses keeps the page and its words, and says why', async () => {
    rpcMock.mockImplementation(
      answering({
        'session.create': () => {
          throw new RequestError({ code: 'bad_request', message: 'Codex is not signed in on this computer.' });
        },
      }),
    );
    openStart();
    await settled();
    await userEvent.type(field(), 'fix the build{Enter}');

    expect(await screen.findByRole('alert')).toHaveTextContent('Codex is not signed in on this computer.');
    expect(field()).toHaveValue('fix the build');
    expect(address()).toBe('/sessions/new?device=dev-mac');
    expect(begin()).toBeEnabled();

    // The reason was about what had been chosen; it goes with the next choice.
    await userEvent.click(agentPill('pi'));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    rpcMock.mockImplementation(answering());
    await userEvent.click(begin());
    await waitFor(() => expect(address()).toBe('/sessions/dev-mac/ses-new'));
    expect(asked('session.send')).toHaveLength(1);
  });

  it.runIf(fixturesAvailable())('says what the computer says when agy is not signed in there (A64)', async () => {
    const { error } = readFixture<{ error: WireError }>(
      'app/reply.error.antigravity-signed-out.json',
    );
    rpcMock.mockImplementation(
      answering({
        'session.create': () => {
          throw new RequestError(error);
        },
      }),
    );
    openStart();
    await settled();
    await userEvent.click(agentPill('Antigravity'));
    await userEvent.click(begin());

    expect(await screen.findByRole('alert')).toHaveTextContent(error.message);
  });

  it('waits for the connection to be back, and says that it does', async () => {
    openStart();
    await settled();
    act(() => useConnection.setState({ status: 'reconnecting' }));

    expect(screen.getByText(strings.connection.offline)).toBeInTheDocument();
    expect(begin()).toBeDisabled();
    act(() => useConnection.setState({ status: 'open' }));
    expect(screen.queryByText(strings.connection.offline)).not.toBeInTheDocument();
    expect(begin()).toBeEnabled();
  });
});

describe('leaving the page', () => {
  it('keeps what was written and chosen for the way back', async () => {
    openStart('/sessions/new?device=dev-mac', '/devices');
    await settled();
    await userEvent.type(field(), 'fix the build');
    await userEvent.click(agentPill('pi'));
    await userEvent.click(screen.getByRole('button', { name: strings.nav.backToSessions }));
    expect(address()).toBe('/sessions');

    // Opened from a conversation on the other computer, it is still the page that was left.
    await userEvent.click(screen.getByRole('button', { name: 'Start another' }));
    await settled();
    expect(field()).toHaveValue('fix the build');
    expect(agentPill('pi')).toBeChecked();
    expect(address()).toBe('/sessions/new?device=dev-mac');
  });

  it('forgets what was chosen when nothing was written', async () => {
    openStart();
    await settled();
    await userEvent.click(agentPill('pi'));
    await userEvent.click(screen.getByRole('button', { name: strings.nav.backToSessions }));
    await userEvent.click(screen.getByRole('button', { name: 'Start another' }));
    await settled();

    expect(agentPill('Claude Code')).toBeChecked();
    expect(address()).toBe('/sessions/new?device=dev-ci');
  });

  it('lets a start that is out go on, without pulling the person along', async () => {
    let answer: (value: unknown) => void = () => undefined;
    rpcMock.mockImplementation(
      answering({ 'session.create': () => new Promise((resolve) => (answer = resolve)) }),
    );
    openStart();
    await settled();
    await userEvent.type(field(), 'fix the build{Enter}');
    await waitFor(() => expect(asked('session.create')).toHaveLength(1));
    await userEvent.click(screen.getByRole('button', { name: strings.nav.backToSessions }));

    answer({ session: madeOf(asked('session.create')[0]!) });
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(address()).toBe('/sessions');
    expect(draftOf(NEW_SESSION)(useDrafts.getState()).text).toBe('');
  });
});

describe('the form', () => {
  it('keeps the keys of an open panel to the panel', async () => {
    render(<StartForm device={devices[0]!} online={devices} fieldRef={{ current: null }} />);
    await settled();
    await userEvent.click(computer());
    fireEvent.keyDown(screen.getAllByRole('option')[1]!, { key: 'Enter', metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 100));

    expect(asked('session.create')).toHaveLength(0);
  });
});
