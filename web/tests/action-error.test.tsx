/**
 * Why something done in a conversation failed, other than what was written in its field: a decision, a
 * Stop, a message taken out of the line. The page is one for all conversations, and by the time the
 * refusal comes another one can be open, or another page. So it is said in the conversation it happened
 * in and waits there, until it is dismissed, something else is asked for there, the request it was about
 * is settled, or it is over.
 */
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { claudeAgent, devices, sessions } from '../mock/fixtures';
import { ChatPage } from '../src/features/chat/ChatPage';
import { RequestError } from '../src/lib/ws';
import type { Session, SessionEvent } from '../src/protocol/types';
import { useChat, type ChatSession } from '../src/stores/chat';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useDrafts } from '../src/stores/drafts';
import { keyOf, useSessions } from '../src/stores/sessions';
import { signOut } from '../src/stores/signOut';
import { strings } from '../src/strings';
import { numbered, timelineOf } from './timelineItems';

const link = vi.hoisted(() => ({ rpc: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: link.rpc,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const nativeScrollTo = HTMLElement.prototype.scrollTo;

beforeAll(() => {
  // jsdom does not scroll; what is said is over the composer.
  HTMLElement.prototype.scrollTo = (() => undefined) as HTMLElement['scrollTo'];
});

afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

const device = { ...devices[0]!, online: true, agents: [claudeAgent] };
const idle: Session = { ...sessions[0]!, title: 'Fix the login', state: 'idle', turn: null };
const asking: Session = { ...idle, state: 'needs_approval' };
const other: Session = { ...idle, session_id: 'ses-other', title: 'Bump Vite' };

const request = {
  kind: 'approval',
  block_id: 'ap-1',
  request_id: 'req-1',
  tool: 'Bash',
  tool_kind: 'shell',
  title: 'pytest -x',
  input: { command: 'pytest -x' },
  status: 'pending',
  options: [
    { id: 'allow', label: 'Allow once', style: 'primary' },
    { id: 'deny', label: 'Deny', style: 'danger' },
  ],
};
const question = {
  kind: 'question',
  block_id: 'q-1',
  request_id: 'req-1',
  status: 'pending',
  questions: [
    { id: 'q1', prompt: 'Which branch?', options: [{ id: 'main', label: 'main' }], multi: false, allow_text: false },
  ],
};

/** Refuses what was asked for last, of a kind; it is out until then. */
const refusals = new Map<string, (reason: unknown) => void>();
const refuse = (type: string, code = 'internal') =>
  act(async () => refusals.get(type)!(new RequestError({ code, message: '' })));
const sent = (type: string) => link.rpc.mock.calls.filter(([name]) => name === type);

/** What the tab holds of a conversation once it has been read. */
function hold({ device_id, session_id }: Session, chat: Partial<ChatSession>): void {
  const key = `${device_id}/${session_id}`;
  useChat.getState().open(device_id, session_id);
  useChat.setState(({ sessions: held }) => ({
    sessions: { ...held, [key]: { ...held[key]!, historyLoaded: true, subscription: 'live', ...chat } },
  }));
}

/** Something happened to the request elsewhere, which is the next thing the device tells of. */
const becomes = (change: Record<string, unknown>) =>
  act(() => {
    const event = { ...numbered(request)[0]!, seq: 2, ...change } as SessionEvent;
    useChat.getState().ingestEvent(asking.session_id, event, asking.device_id);
  });

/** The page of a conversation, with the other one in the list beside it, and another page a link away. */
function openChat(session: Session, chat: Partial<ChatSession>): void {
  useSessions.setState({
    sessions: { [keyOf(session)]: session, [keyOf(other)]: other },
    loaded: true,
    agentFilter: null,
  });
  hold(session, chat);
  hold(other, {});
  render(
    <MemoryRouter initialEntries={[`/sessions/${keyOf(session)}`]}>
      <Link to="/devices">Another page</Link>
      <Link to={`/sessions/${keyOf(session)}`}>And back</Link>
      <Routes>
        <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
        <Route path="*" element={null} />
      </Routes>
    </MemoryRouter>,
  );
}

const press = (name: string) => userEvent.setup().click(screen.getByRole('button', { name }));
const goTo = ({ title }: Session) =>
  userEvent.setup().click(screen.getByRole('button', { name: new RegExp(title) }));
const follow = (name: string) => userEvent.setup().click(screen.getByRole('link', { name }));
const said = () => screen.queryAllByRole('alert').map((line) => line.textContent);
const isOffline = expect.stringContaining(strings.errors.deviceOffline);

beforeEach(() => {
  refusals.clear();
  link.rpc.mockReset();
  link.rpc.mockImplementation(
    (type: string) => new Promise((_, reject) => void refusals.set(type, reject)),
  );
  useDevices.setState({ devices: [device], loaded: true, error: null, updateErrors: {} });
  useChat.getState().reset();
  // Never 'open', so the page does not subscribe over the mocked socket.
  useConnection.setState({ status: 'closed' });
});

describe('a decision that is refused', () => {
  beforeEach(() => openChat(asking, { timeline: timelineOf(request) }));

  /** Decides, and is refused while the conversation is still open. */
  async function decideInVain(): Promise<void> {
    await press('Allow once');
    await refuse('session.approve', 'device_offline');
    expect(said()).toEqual([isOffline]);
  }

  it('is told to whoever comes back to the conversation, and not over another one', async () => {
    await press('Allow once');
    await goTo(other);
    await refuse('session.approve', 'device_offline');
    expect(said()).toEqual([]);

    await goTo(asking);
    expect(said()).toEqual([isOffline]);
    expect(screen.getByRole('button', { name: 'Allow once' })).toBeEnabled();
  });

  it('is told to whoever comes back from another page', async () => {
    await press('Allow once');
    await follow('Another page');
    await refuse('session.approve', 'device_offline');
    await follow('And back');
    expect(said()).toEqual([isOffline]);

    await follow('Another page');
    await follow('And back');
    expect(said()).toEqual([isOffline]);
  });

  it.each([
    ['it is dismissed', () => press(strings.common.dismiss)],
    ['the person decides again', () => press('Allow once')],
    [
      'the request is settled in the terminal',
      () => becomes({ status: 'resolved', decision: { option_id: 'allow', by: 'terminal' } }),
    ],
    ['the request expires', () => becomes({ status: 'expired' })],
  ])('is said no longer once %s, nor on the way back', async (_, end) => {
    await decideInVain();
    await end();
    expect(said()).toEqual([]);
    await goTo(other);
    await goTo(asking);
    expect(said()).toEqual([]);
  });

  it('is said no longer once its computer is back, wherever the person is by then', async () => {
    await decideInVain();
    await follow('Another page');
    for (const online of [false, true]) act(() => useDevices.getState().upsert({ ...device, online }));
    await follow('And back');
    expect(said()).toEqual([]);
  });

  it('is not said of a request that has been settled before', async () => {
    await press('Allow once');
    becomes({ status: 'resolved', decision: { option_id: 'allow', by: 'terminal' } });
    await refuse('session.approve', 'not_found');
    expect(said()).toEqual([]);
  });

  it('is said to somebody back until the transcript shows that the request was settled', async () => {
    await decideInVain();
    await goTo(other);
    // It has been let go of meanwhile, and is read again from its newest page, far below the request.
    act(() => hold(asking, { historyLoaded: false, subscription: 'pending', timeline: timelineOf() }));
    await goTo(asking);
    expect(said()).toEqual([isOffline]);

    act(() => hold(asking, { timeline: timelineOf({ ...request, block_id: 'ap-9', request_id: 'req-9' }) }));
    expect(said()).toEqual([]);
    act(() => hold(asking, { historyLoaded: false, subscription: 'pending', timeline: timelineOf() }));
    expect(said()).toEqual([]);
  });

  it('is nothing to the other conversation, which has something of its own to say', async () => {
    await decideInVain();
    act(() => useSessions.getState().upsert({ ...other, state: 'running', turn: { turn_id: 't', started_at: 1 } }));
    await goTo(other);
    await press(strings.compose.stop);
    await refuse('session.stop');
    expect(said()).toEqual([expect.stringContaining(strings.errors.stopFailed)]);
    await press(strings.common.dismiss);

    await goTo(asking);
    expect(said()).toEqual([isOffline]);
  });

  it('leaves nothing behind when it is a sign-out that ends it', async () => {
    await press('Allow once');
    act(signOut);
    await refuse('session.approve');
    expect(useDrafts.getState().failures).toEqual({});
  });
});

/** The rule is the page's, so it is the same for whatever else it asks the device for. */
describe('what else is refused after the person has left', () => {
  const removeQueued = async () => {
    await press(strings.composer.upNextCount(1));
    await press(strings.chat.queuedRemove);
  };
  const answerOnCard = async () => {
    await userEvent.setup().click(screen.getByRole('radio', { name: 'main' }));
    await press(strings.chat.submitAnswer);
  };

  it.each<[string, Session, Partial<ChatSession>, () => Promise<void>, string, string]>([
    [
      'a Stop',
      { ...idle, state: 'running', turn: { turn_id: 'turn-1', started_at: 1 } },
      {},
      () => press(strings.compose.stop),
      'session.stop',
      strings.errors.stopFailed,
    ],
    [
      'a takeover',
      { ...idle, control: 'terminal' },
      {},
      () => press(strings.compose.takeOver),
      'session.takeover',
      strings.errors.takeoverFailed,
    ],
    [
      'a message that was to leave the line',
      { ...idle, state: 'running', turn: { turn_id: 'turn-1', started_at: 1 } },
      { queue: [{ id: 'q-1', text: 'Then run the full test suite.', ts: 1 }] },
      removeQueued,
      'session.queue_remove',
      strings.errors.queueRemoveFailed,
    ],
    [
      'an answer given on the card',
      { ...idle, state: 'needs_input' },
      { timeline: timelineOf(question) },
      answerOnCard,
      'session.answer',
      strings.errors.answerFailed,
    ],
  ])('is told in the conversation it was asked in: %s', async (_, session, chat, ask, type, sentence) => {
    openChat(session, chat);
    await ask();
    expect(sent(type)).toHaveLength(1);
    await goTo(other);
    await refuse(type);
    expect(said()).toEqual([]);

    await goTo(session);
    expect(said()).toEqual([expect.stringContaining(sentence)]);
  });
});
