/**
 * `docs/DESIGN.md` § "The composer" — **A draft belongs to its session**.
 *
 * The chat route keeps one `ChatPage` across a session switch, so everything
 * the composer held in its own state used to follow the reader into the next
 * conversation: the words, the files, and a running dictation. This suite
 * drives the real page through the sidebar, the way a reader switches.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { ChatPage } from '../src/features/chat/ChatPage';
import { RequestError } from '../src/lib/ws';
import { useChat } from '../src/stores/chat';
import { useCommands } from '../src/stores/commands';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useDrafts } from '../src/stores/drafts';
import { useOutbox } from '../src/stores/outbox';
import { keyOf, useSessions } from '../src/stores/sessions';
import { signOut } from '../src/stores/signOut';
import { useStart } from '../src/stores/start';
import { emptyTimeline } from '../src/stores/timeline';
import { strings } from '../src/strings';
import { codexAgent, commandsFor, devices as deviceFixtures } from '../mock/fixtures';
import type { QuestionEvent, Session } from '../src/protocol/types';
import { composerField as field } from './composerField';
import { pressClock } from './pressClock';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const nativeScrollTo = HTMLElement.prototype.scrollTo;

beforeAll(() => {
  HTMLElement.prototype.scrollTo = function scrollToStub(this: HTMLElement) {
    // jsdom does not scroll; this suite is about the composer.
  } as HTMLElement['scrollTo'];
});

afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

const device = { ...deviceFixtures[0]!, device_id: 'dev-mac', agents: [codexAgent] };

const session = (id: string, title: string): Session => ({
  session_id: id,
  device_id: 'dev-mac',
  agent: 'codex',
  title,
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'idle',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'gpt-5.4-codex',
  permission_mode: 'on-request',
  effort: 'medium',
  speed: null,
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
});

const sessionA = session('ses-a', 'Session A');
const sessionB = session('ses-b', 'Session B');
const keyA = keyOf(sessionA);
const keyB = keyOf(sessionB);

/** What an agent asks in either of them, to be answered in the field. */
const question = {
  seq: 4,
  ts: 1,
  kind: 'question',
  block_id: 'q-block',
  request_id: 'req-1',
  status: 'pending',
  questions: [{ id: 'q1', prompt: 'Which branch?', options: [], multi: false, allow_text: true }],
} as QuestionEvent;

/** The chat route, started on A, with B one sidebar click away. */
function renderChat() {
  render(
    <MemoryRouter initialEntries={[`/sessions/dev-mac/${sessionA.session_id}`]}>
      <Routes>
        <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
        <Route path="/sessions/new" element={<h1>new session</h1>} />
      </Routes>
    </MemoryRouter>,
  );
}

const openFromSidebar = async (title: string): Promise<void> => {
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: new RegExp(title) }));
};

beforeEach(() => {
  rpcMock.mockReset();
  rpcMock.mockImplementation(async (type: string) => (type === 'session.commands' ? { commands: [] } : {}));
  useCommands.getState().reset();
  useSessions.setState({
    sessions: { [keyA]: sessionA, [keyB]: sessionB },
    loaded: true,
    agentFilter: null,
  });
  useDevices.setState({ devices: [device], loaded: true, updateErrors: {} });
  useChat.setState({ sessions: {} });
  useOutbox.setState({ pending: {} });
  useDrafts.getState().reset();
  useStart.getState().reset();
  // Never 'open', so the page does not subscribe over the mocked socket.
  useConnection.setState({ status: 'closed' });
});

describe('a draft belongs to its session', () => {
  it('leaves A’s words with A and shows B’s own', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(field());
    await user.keyboard('secret for session A');
    expect(field()).toHaveValue('secret for session A');

    await openFromSidebar('Session B');
    expect(field()).toHaveValue('');

    await user.click(field());
    await user.keyboard('for B alone');
    await openFromSidebar('Session A');
    expect(field()).toHaveValue('secret for session A');

    await openFromSidebar('Session B');
    expect(field()).toHaveValue('for B alone');
  });

  it('never offers A’s words as the answer to a question waiting in B', async () => {
    const user = userEvent.setup();
    useChat.setState({
      sessions: {
        [keyB]: {
          key: keyB,
          deviceId: 'dev-mac',
          sessionId: 'ses-b',
          timeline: {
            ...emptyTimeline(),
            order: ['q-block'],
            items: {
              'q-block': {
                key: 'q-block',
                seq: 4,
                ts: 1,
                parentBlockId: null,
                event: question,
              },
            },
            lastSeq: 4,
          },
          todos: [],
          todosSeq: 0,
          queue: [],
          queueSeq: 0,
          usage: null,
          subscription: 'live',
          historyLoading: false,
          historyHasMore: false,
          historyLoaded: true,
          pagesAsked: 1,
          repairing: false,
          generation: 0,
          error: null,
          closedSeq: null,
        },
      },
    });
    renderChat();

    await user.click(field());
    await user.keyboard('secret for session A');
    await openFromSidebar('Session B');

    // The composer is B's answer field, and it has nothing to submit.
    expect(field()).toHaveValue('');
    expect(field()).toHaveAttribute('placeholder', strings.compose.answer);
    expect(screen.getByRole('button', { name: strings.compose.sendAnswer })).toBeDisabled();
  });

  it('keeps A’s attachments out of B and hands them back to A', async () => {
    renderChat();
    useDrafts
      .getState()
      .addAttachments(keyA, [
        { name: 'trace.log', mime: 'text/plain', size: 4, data_base64: 'AAAA' },
      ]);

    await waitFor(() => expect(screen.getByText('trace.log')).toBeInTheDocument());
    await openFromSidebar('Session B');
    expect(screen.queryByText('trace.log')).not.toBeInTheDocument();

    await openFromSidebar('Session A');
    expect(screen.getByText('trace.log')).toBeInTheDocument();
  });

  it('goes to a new session on its computer, in its folder and with its agent for /new (A82)', async () => {
    renderChat();
    const user = userEvent.setup();
    await user.click(field());
    await user.keyboard('/new{Enter}{Enter}');
    expect(await screen.findByRole('heading', { name: 'new session' })).toBeInTheDocument();
    const { device_id: deviceId, agent, cwd: folder } = sessionA;
    expect(useStart.getState().choices).toMatchObject({ deviceId, agent, folder, typed: false });
    expect(useDrafts.getState().drafts[keyA]?.text ?? '').toBe('');
  });

  it('goes to the session that was found with /resume, and leaves an empty field behind (A81)', async () => {
    const able = { ...codexAgent, capabilities: [...codexAgent.capabilities, 'past_sessions'] };
    useDevices.setState({ devices: [{ ...device, agents: [able] }] });
    const { session_id, agent, cwd, title, updated_at } = sessionB;
    const found = [{ session_id, agent, cwd, title, updated_at, listed: true }];
    const answers: Record<string, object> = {
      'device.sessions': { sessions: found },
      'session.commands': { commands: [] },
    };
    rpcMock.mockImplementation(async (type: string) => answers[type] ?? {});
    renderChat();
    const user = userEvent.setup();
    await user.click(field());
    await user.keyboard('/resume ');
    await screen.findByRole('option', { name: /^Session B/ });
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('heading', { name: 'Session B' })).toBeInTheDocument();
    expect(field()).toHaveValue('');
    expect(useDrafts.getState().drafts).toEqual({});
  });
});

/**
 * A send is refused when its computer has been away for a while, so its page may have been left by
 * then. What it took out of the field goes back there, and the reason goes with it.
 */
describe('what comes back once the person has left', () => {
  const FILE = { name: 'trace.log', mime: 'text/plain', size: 4, data_base64: 'AAAA' };
  const isOffline = expect.stringContaining(strings.errors.deviceOffline);
  const said = () => screen.queryAllByRole('alert').map((line) => line.textContent);
  const press = (name: string) => userEvent.setup().click(screen.getByRole('button', { name }));
  const asked = (type: string) => rpcMock.mock.calls.filter(([name]) => name === type).map(([, params]) => params);
  const write = async (text: string): Promise<void> => {
    const user = userEvent.setup();
    await user.click(field());
    await user.keyboard(text);
  };

  /** Refuses what was sent last, which is out until then. */
  let refuse: (code: string, message?: string) => Promise<void>;
  let clock: ReturnType<typeof pressClock>;

  /** Sends from A, and goes to B before the answer comes. */
  async function sendAndLeave(text: string, files: (typeof FILE)[] = []): Promise<void> {
    act(() => void useDrafts.getState().addAttachments(keyA, files));
    if (text !== '') await write(text);
    await press(strings.compose.send);
    await openFromSidebar('Session B');
  }

  beforeEach(() => {
    clock = pressClock();
    for (const { device_id, session_id } of [sessionA, sessionB]) {
      useChat.getState().open(device_id, session_id);
    }
    useCommands.setState({
      entries: { 'ses-a': { commands: commandsFor('codex'), at: Date.now(), loading: false } },
    });
    rpcMock.mockImplementation((type: string) => {
      if (!['session.send', 'session.command', 'session.answer'].includes(type)) return Promise.resolve({});
      return new Promise((_, reject) => {
        refuse = (code, message = '') =>
          act(async () => reject(new RequestError({ code, message })));
      });
    });
    renderChat();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useCommands.getState().reset();
  });

  it.each([
    ['a message with its files', 'run the tests', [FILE], 'device_offline', strings.errors.deviceOffline],
    ['a command', '/compact', [], 'bad_request', 'there is nothing to compact'],
  ])('is %s, which waits in its conversation with the reason', async (_, text, files, code, reason) => {
    await sendAndLeave(text, files);
    await refuse(code, 'there is nothing to compact');
    // It is nothing to do with the conversation that is open.
    expect(said()).toEqual([]);
    expect(field()).toHaveValue('');

    await openFromSidebar('Session A');
    expect(said()).toEqual([expect.stringContaining(reason)]);
    expect(field()).toHaveValue(text);
    for (const { name } of files) expect(screen.getByText(name)).toBeInTheDocument();
  });

  // A85: a turn had begun there, so the line has gone once more by then, into the queue.
  it.each([
    ['before it was refused', true],
    ['while it was out for the second time', false],
  ])('is a command that the queue refused as well, and why that did, if the person left %s', async (_, early) => {
    await write('/compact');
    await press(strings.compose.send);
    if (early) await openFromSidebar('Session B');
    await refuse('conflict', 'wait for the turn to finish');
    if (!early) await openFromSidebar('Session B');
    // For its own conversation, whichever is open.
    expect(asked('session.send')).toEqual([{ session_id: 'ses-a', text: '/compact', mode: 'queue' }]);
    await refuse('conflict', 'the terminal is busy');
    expect(said()).toEqual([]);
    expect(field()).toHaveValue('');

    await openFromSidebar('Session A');
    expect(said()).toEqual([expect.stringContaining('the terminal is busy')]);
    expect(said()).toEqual([expect.not.stringContaining('wait for the turn to finish')]);
    expect(field()).toHaveValue('/compact');
    expect(asked('session.command')).toHaveLength(1);
    expect(asked('session.send')).toHaveLength(1);
  });

  /** It is written in the same field, so it is no different, but for a question that is over. */
  describe('of an answer', () => {
    beforeEach(async () => {
      act(() => useChat.getState().ingestEvent('ses-a', question));
      await write('release/1.2');
      await press(strings.compose.sendAnswer);
      expect(field()).toHaveValue('');
    });

    it('is its words, which wait in its conversation with the reason', async () => {
      await openFromSidebar('Session B');
      await refuse('device_offline');
      expect(said()).toEqual([]);
      expect(field()).toHaveValue('');

      await openFromSidebar('Session A');
      expect(said()).toEqual([isOffline]);
      expect(field()).toHaveValue('release/1.2');
    });

    it('is said once, over the words, to whoever has stayed', async () => {
      await refuse('device_offline');
      expect(said()).toEqual([isOffline]);
      expect(document.querySelector('.composer')).toHaveTextContent(strings.errors.deviceOffline);
      expect(field()).toHaveValue('release/1.2');
    });

    // F1: its card says how it ended.
    it('is the words alone if the question had ended before', async () => {
      await openFromSidebar('Session B');
      await refuse('not_found');
      expect(said()).toEqual([]);

      await openFromSidebar('Session A');
      expect(said()).toEqual([]);
      expect(field()).toHaveValue('release/1.2');
    });
  });

  // A sign-out refuses whatever is still out.
  it.each([
    ['a command', '/compact', strings.compose.send],
    ['an answer', 'release/1.2', strings.compose.sendAnswer],
  ])('is nobody’s once the account has signed out: %s', async (what, text, button) => {
    if (what === 'an answer') act(() => useChat.getState().ingestEvent('ses-a', question));
    await write(text);
    await press(button);
    act(signOut);
    await refuse('internal');
    expect(useDrafts.getState().drafts).toEqual({});
  });

  it('is said at once to a person who has come back before it', async () => {
    await sendAndLeave('run the tests', [FILE]);
    await openFromSidebar('Session A');
    expect(field()).toHaveValue('');

    await refuse('device_offline');
    expect(said()).toEqual([isOffline]);
    expect(field()).toHaveValue('run the tests');
    expect(screen.getByText(FILE.name)).toBeInTheDocument();
  });

  // It can be there and gone in the moment between the press and the way out.
  it('is there again for whoever left right after it was said', async () => {
    await write('run the tests');
    await press(strings.compose.send);
    await refuse('device_offline');
    expect(said()).toEqual([isOffline]);

    await openFromSidebar('Session B');
    expect(said()).toEqual([]);
    await openFromSidebar('Session A');
    expect(said()).toEqual([isOffline]);
    expect(field()).toHaveValue('run the tests');
  });

  it.each([
    ['has left', true],
    ['has stayed', false],
  ])('is both of two messages, and why each did, for a person who %s', async (_, leaves) => {
    const refusals: (typeof refuse)[] = [];
    for (const text of ['run the tests', 'and lint']) {
      await write(text);
      await press(strings.compose.send);
      refusals.push(refuse);
    }
    if (leaves) await openFromSidebar('Session B');
    await refusals[0]!('device_offline');
    await refusals[1]!('too_large');
    if (leaves) await openFromSidebar('Session A');

    expect(field()).toHaveValue('run the tests\n\nand lint');
    expect(said()).toEqual([isOffline]);
    expect(said()).toEqual([expect.stringContaining(strings.errors.tooLarge)]);
  });

  it.each([
    ['is still writing them', false],
    ['has left them there', true],
  ])('goes in front of newer words, with the reason, if the person %s', async (_, leftAgain) => {
    await sendAndLeave('run the tests');
    await openFromSidebar('Session A');
    await write('and bump Vite');
    if (leftAgain) await openFromSidebar('Session B');

    await refuse('device_offline');
    if (leftAgain) await openFromSidebar('Session A');
    expect(field()).toHaveValue('run the tests\n\nand bump Vite');
    expect(said()).toEqual([isOffline]);
  });

  it.each([
    ['in words of their own', 'and', ' bump Vite', 'run the tests\n\nand bump Vite'],
    ['on its last line', '', ' once more', 'run the tests once more'],
  ])('keeps its reason while the person writes on behind it, %s', async (_, before, more, words) => {
    await sendAndLeave('run the tests');
    await openFromSidebar('Session A');
    if (before !== '') await write(before);
    await refuse('device_offline');
    await write(more);
    expect(field()).toHaveValue(words);
    expect(said()).toEqual([isOffline]);

    await openFromSidebar('Session B');
    await openFromSidebar('Session A');
    expect(said()).toEqual([isOffline]);
    expect(field()).toHaveValue(words);
  });

  it.each([
    [
      'the words were written over',
      'run the tests',
      [],
      async () => {
        await userEvent.setup().clear(field());
        await write('and bump Vite');
      },
      'and bump Vite',
    ],
    [
      'its only file was taken out',
      '',
      [FILE],
      () => press(strings.a11y.choice(strings.common.remove, FILE.name)),
      '',
    ],
  ])('has no reason any more once %s', async (_, text, files, change, words) => {
    await sendAndLeave(text, files);
    await refuse('device_offline');
    await openFromSidebar('Session A');
    expect(said()).toEqual([isOffline]);
    await change();
    expect(said()).toEqual([]);

    await openFromSidebar('Session B');
    await openFromSidebar('Session A');
    expect(field()).toHaveValue(words);
    expect(said()).toEqual([]);
  });

  it.each([
    ['is dismissed', () => press(strings.common.dismiss)],
    ['is sent again', () => press(strings.compose.send)],
    [
      'has its computer back',
      async () => {
        for (const online of [false, true]) act(() => useDevices.getState().upsert({ ...device, online }));
      },
    ],
  ])('is not said any more once it %s', async (_, end) => {
    await sendAndLeave('run the tests');
    await refuse('device_offline');
    await openFromSidebar('Session A');
    expect(said()).toEqual([isOffline]);

    clock.later();
    await end();
    expect(said()).toEqual([]);
    await openFromSidebar('Session B');
    await openFromSidebar('Session A');
    expect(said()).toEqual([]);
  });
});
