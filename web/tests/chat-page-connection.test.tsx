/**
 * What is asked for on the page of a conversation while the app has no connection. None of it leaves,
 * so the page says that there is no connection, and not that the computer is offline, which nobody
 * can know just then, and says it no longer than that is true. And nothing is lost: the words are
 * still in the field, the card and the turn still wait, and a message that may have arrived before
 * is still one that may have. All of this is the app's own code; only the browser's socket is a
 * stand-in.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { claudeAgent, devices, sessions } from '../mock/fixtures';
import { ChatPage } from '../src/features/chat/ChatPage';
import type { SocketLike } from '../src/lib/ws';
import type { Session } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useDrafts } from '../src/stores/drafts';
import { useOutbox } from '../src/stores/outbox';
import { keyOf, useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { asked, numbered, said } from './timelineItems';

interface Frame {
  type: string;
  id: string;
}

/** The browser's end of a connection, which the test opens, answers on and loses. */
class FakeSocket implements SocketLike {
  static latest: FakeSocket;
  readonly sent: Frame[] = [];
  onopen: SocketLike['onopen'] = null;
  onclose: SocketLike['onclose'] = null;
  onerror: SocketLike['onerror'] = null;
  onmessage: SocketLike['onmessage'] = null;

  constructor() {
    FakeSocket.latest = this;
  }

  send(data: string): void {
    this.sent.push(JSON.parse(data) as Frame);
  }

  close(): void {
    /* the test says when a connection ends */
  }
}

const running: Session = sessions[0]!;
const idle: Session = { ...running, state: 'idle', turn: null };
const waiting: Session = { ...running, state: 'needs_approval' };
/** Another conversation, on a computer of its own. */
const other: Session = { ...idle, session_id: 'ses-other', device_id: 'dev-other', title: 'Bump Vite' };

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

const connect = () => act(async () => FakeSocket.latest.onopen?.({}));
const lose = () => act(async () => FakeSocket.latest.onclose?.({ code: 1006 }));
/** The app dials again, and gets through. */
async function comeBack(): Promise<void> {
  await act(async () => void vi.advanceTimersByTime(1_000));
  await connect();
}

/** What the page sent over the connection there is now, of one kind. */
const sent = (type: string): Frame[] => FakeSocket.latest.sent.filter((frame) => frame.type === type);

/** What the gateway replies to the last question of a kind. */
const reply = (type: string, body: Record<string, unknown>) =>
  act(async () => {
    const id = sent(type).at(-1)?.id;
    FakeSocket.latest.onmessage?.({ data: JSON.stringify({ type: 'reply', id, ...body }) });
  });
const answer = (type: string, result: unknown) => reply(type, { ok: true, result });
const refuse = (type: string, code: string, message: string) =>
  reply(type, { ok: false, error: { code, message } });

/** What the gateway says of the conversation's computer. */
const computerIs = (online: boolean) =>
  act(async () => {
    const device = { ...devices[0]!, agents: [claudeAgent], online };
    FakeSocket.latest.onmessage?.({ data: JSON.stringify({ type: 'device.updated', device }) });
  });

/** The conversation on its page, read over a connection that is there. */
async function open(session: Session, ...events: Record<string, unknown>[]) {
  useSessions.setState({ sessions: { [keyOf(session)]: session }, loaded: true, agentFilter: null });
  render(
    <MemoryRouter initialEntries={[`/sessions/${keyOf(session)}`]}>
      <Routes>
        <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
      </Routes>
    </MemoryRouter>,
  );
  await connect();
  await answer('session.subscribe', { session, events: [], resync: false });
  await answer('session.history', { events: numbered(...events), has_more: false });
}

const write = (text: string) => fireEvent.change(field(), { target: { value: text } });
const button = (name: string) => screen.getByRole('button', { name });
const press = (name: string) => act(async () => void fireEvent.click(button(name)));
/** Opens a conversation from the list beside the one that is open. */
const goTo = ({ title }: Session) =>
  act(async () => void fireEvent.click(screen.getByRole('button', { name: new RegExp(title) })));
const transcript = () => document.querySelector('.timeline');
/** What the page reports as failed, over the composer and in it. */
const reported = () => screen.queryAllByRole('alert').map((strip) => strip.textContent);
const noConnection = expect.stringContaining(strings.errors.disconnected);
const unconfirmed = expect.stringContaining(strings.composer.deliveryUnconfirmed);
/** How far a message that is still on its way has got, as the line under it says. */
const delivery = () => document.querySelector('.delivery-chip')?.textContent ?? null;

// jsdom has no scrolling, and the transcript scrolls itself to its latest row.
const nativeScrollTo = HTMLElement.prototype.scrollTo;
beforeAll(() => {
  HTMLElement.prototype.scrollTo = () => undefined;
});
afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  vi.stubGlobal('WebSocket', FakeSocket);
  const device = { ...devices[0]!, online: true, agents: [claudeAgent] };
  useDevices.setState({ devices: [device], loaded: true, error: null, updateErrors: {} });
  useChat.getState().reset();
  useOutbox.getState().reset();
  useConnection.getState().connect(() => undefined);
});

afterEach(() => {
  useConnection.getState().disconnect();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('without a connection', () => {
  it('a message stays in the field', async () => {
    await open(idle, said('a1'));
    await lose();
    write('run the tests');
    await press(strings.compose.send);

    expect(reported()).toEqual([noConnection]);
    expect(field()).toHaveValue('run the tests');
    // It never left, so there is nothing to confirm either.
    expect(useOutbox.getState().pending).toEqual({});
    expect(transcript()).not.toHaveTextContent('run the tests');
  });

  it('a request still waits for its answer', async () => {
    await open(waiting, request);
    await lose();
    await press('Allow once');

    expect(reported()).toEqual([noConnection]);
    expect(button('Allow once')).toBeEnabled();
  });

  it('a turn goes on, and can still be stopped', async () => {
    await open(running, said('a1'));
    await lose();
    await press(strings.compose.stop);

    expect(reported()).toEqual([noConnection]);
    expect(button(strings.compose.stop)).toBeEnabled();
  });
});

/**
 * A conversation is opened over a connection, so of one that is picked without any the tab holds
 * nothing but its line in the list. The page offers what it always does, and says the same.
 */
describe('without a connection, in a conversation picked only now', () => {
  const file = { name: 'trace.log', mime: 'text/plain', data_base64: 'aGk=' };

  async function pick(session: Session): Promise<void> {
    await open(idle, said('a1'));
    act(() => {
      useDevices.getState().upsert({ ...devices[0]!, device_id: session.device_id, online: true });
      useSessions.getState().upsert(session);
    });
    await lose();
    await goTo(session);
  }

  it('a message stays in the field with its file, and goes once there is one', async () => {
    await pick(other);
    write('run the tests');
    act(() => void useDrafts.getState().addAttachments(keyOf(other), [{ ...file, size: 2 }]));
    await press(strings.compose.send);

    expect(reported()).toEqual([noConnection]);
    expect(field()).toHaveValue('run the tests');
    expect(screen.getByText(file.name)).toBeInTheDocument();
    expect(useOutbox.getState().pending).toEqual({});

    await comeBack();
    expect(reported()).toEqual([]);
    await press(strings.compose.send);
    expect(sent('session.send')).toEqual([
      expect.objectContaining({
        session_id: other.session_id,
        text: 'run the tests',
        attachments: [file],
      }),
    ]);
    expect(field()).toHaveValue('');
  });

  it('a turn goes on, and is stopped once there is one', async () => {
    await pick({ ...other, state: 'running', turn: running.turn });
    await press(strings.compose.stop);
    expect(reported()).toEqual([noConnection]);
    expect(button(strings.compose.stop)).toBeEnabled();

    await comeBack();
    expect(reported()).toEqual([]);
    await press(strings.compose.stop);
    expect(sent('session.stop')).toEqual([
      expect.objectContaining({ session_id: other.session_id }),
    ]);
  });
});

describe('once there is a connection again', () => {
  it('nothing says any more that there is none', async () => {
    await open(running, said('a1'));
    await lose();
    await press(strings.compose.stop);
    write('run the tests');
    await press(strings.compose.send);
    expect(reported()).toEqual([noConnection, noConnection]);

    await comeBack();
    expect(reported()).toEqual([]);
    expect(field()).toHaveValue('run the tests');
  });

  // The first message of a new session: the page that sent it has gone, so the reason it came back
  // waits with its words.
  it('nor does a message that came back from another page', async () => {
    await open(idle, said('a1'));
    await lose();
    const back = { text: 'run the tests', attachments: [], reason: strings.errors.disconnected };
    act(() => useDrafts.getState().refuse(keyOf(idle), back));
    expect(reported()).toEqual([noConnection]);

    await comeBack();
    expect(reported()).toEqual([]);
    expect(field()).toHaveValue('run the tests');
  });

  it('nor does one that was left with its reason, whichever conversation is open', async () => {
    await open(idle, said('a1'));
    act(() => useSessions.getState().upsert(other));
    await lose();
    write('run the tests');
    await press(strings.compose.send);
    await goTo(other);
    expect(reported()).toEqual([]);
    await goTo(idle);
    expect(reported()).toEqual([noConnection]);

    await goTo(other);
    await comeBack();
    await goTo(idle);
    expect(reported()).toEqual([]);
    expect(field()).toHaveValue('run the tests');
  });

  it('nor does a decision that was refused in a conversation left since', async () => {
    await open(waiting, request);
    act(() => useSessions.getState().upsert(other));
    await lose();
    await press('Allow once');
    expect(reported()).toEqual([noConnection]);

    await goTo(other);
    await comeBack();
    await goTo(waiting);
    expect(button('Allow once')).toBeEnabled();
    expect(reported()).toEqual([]);
  });

  it('every other failure is still there to be read', async () => {
    await open(running, said('a1'));
    await press(strings.compose.stop);
    write('run the tests');
    await press(strings.compose.send);
    await refuse('session.send', 'agent_unavailable', 'the agent is not signed in');
    // Nobody knows what became of the Stop that went down with the connection.
    await lose();
    const failures = [strings.errors.stopFailed, 'the agent is not signed in'].map((words) =>
      expect.stringContaining(words),
    );
    expect(reported()).toEqual(failures);

    await comeBack();
    expect(reported()).toEqual(failures);
  });
});

/** The gateway says so, and all of the page goes by that. */
describe('while the computer is offline', () => {
  const offered = (name: string) => screen.queryByRole('button', { name });

  it('a turn cannot be stopped, and can again once it is back', async () => {
    await open(running, said('a1'));
    await computerIs(false);
    expect(offered(strings.compose.stop)).toBeNull();
    expect(button(strings.compose.send)).toBeDisabled();
    expect(field()).toHaveAttribute('placeholder', strings.compose.offline);

    // Without a connection nobody knows better.
    await lose();
    expect(offered(strings.compose.stop)).toBeNull();
    await comeBack();

    await computerIs(true);
    expect(button(strings.compose.stop)).toBeEnabled();
  });

  it('a session its terminal has cannot be taken over, and can again once it is back', async () => {
    await open({ ...running, control: 'terminal' }, said('a1'));
    expect(button(strings.compose.takeOver)).toBeEnabled();
    await computerIs(false);
    expect(offered(strings.compose.takeOver)).toBeNull();
    expect(field()).toHaveAttribute('placeholder', strings.compose.offline);

    await computerIs(true);
    expect(button(strings.compose.takeOver)).toBeEnabled();
  });
});

/**
 * A computer is gone before the gateway calls it offline, so its refusals can be ahead of the list.
 * That the list has it online is therefore no reason to take one back; that it has come back is.
 */
describe('once the computer is back', () => {
  const isOffline = expect.stringContaining(strings.errors.deviceOffline);

  /** A message from the field and an answer on the card, which are out until `refuseBoth`. */
  async function askBoth(): Promise<void> {
    await open(waiting, request);
    write('run the tests');
    await press(strings.compose.send);
    await press('Allow once');
  }
  async function refuseBoth(): Promise<void> {
    await refuse('session.send', 'device_offline', 'the device is offline');
    await refuse('session.approve', 'device_offline', 'the device is offline');
    expect(reported()).toEqual([isOffline, isOffline]);
  }

  afterEach(() => useSettings.setState({ language: 'en' }));

  it.each(['en', 'zh-Hans'] as const)(
    'nothing says any more that it is offline, read in %s by then',
    async (language) => {
      await askBoth();
      await refuseBoth();
      await computerIs(false);
      expect(reported()).toEqual([isOffline, isOffline]);

      act(() => useSettings.setState({ language }));
      await computerIs(true);
      expect(reported()).toEqual([]);
      expect(field()).toHaveValue('run the tests');
      expect(button('Allow once')).toBeEnabled();
    },
  );

  it('a refusal stays if the list has had it online all along', async () => {
    await askBoth();
    await refuseBoth();
    // The gateway has something else to say of it.
    await computerIs(true);
    expect(reported()).toEqual([isOffline, isOffline]);
  });

  it('a refusal that comes only then is still there to be read', async () => {
    await askBoth();
    await computerIs(false);
    await computerIs(true);
    await refuseBoth();
  });

  it('so is every other failure', async () => {
    await askBoth();
    await refuse('session.send', 'device_offline', 'the device is offline');
    await refuse('session.approve', 'internal', 'the agent has gone');
    const gone = expect.stringContaining('the agent has gone');
    expect(reported()).toEqual([gone, isOffline]);

    await computerIs(false);
    await computerIs(true);
    expect(reported()).toEqual([gone]);
  });

  // The page is one for all conversations, and so is its strip.
  it('nor is it said over a conversation whose computer is online', async () => {
    await open(waiting, request);
    await computerIs(false);
    await press('Allow once');
    await refuse('session.approve', 'device_offline', 'the device is offline');
    expect(reported()).toEqual([isOffline]);

    act(() => {
      useDevices.getState().upsert({ ...devices[0]!, device_id: other.device_id, online: true });
      useSessions.getState().upsert(other);
    });
    await goTo(other);
    expect(reported()).toEqual([]);
  });
});

/**
 * Its words have no field to go back to, and it may have arrived. So it stays, words and all, until
 * the device has it or the person gives it up, and no Retry that fails says anything against that.
 */
describe('a message nobody confirmed', () => {
  /** Sends one, whose answer goes down with the connection. */
  async function sendAndLose(): Promise<Frame> {
    await open(idle, said('a1'));
    write('run the tests');
    await press(strings.compose.send);
    expect(delivery()).toBe(strings.chat.sending);
    const [message] = sent('session.send');
    await lose();
    expect(reported()).toEqual([unconfirmed]);
    return message!;
  }

  it('is called that under its bubble too, until it is sent again', async () => {
    await sendAndLose();
    expect(delivery()).toBe(strings.composer.deliveryUnconfirmed);

    await comeBack();
    expect(delivery()).toBe(strings.composer.deliveryUnconfirmed);
    await press(strings.common.retry);
    expect(delivery()).toBe(strings.chat.sending);
  });

  it('stays without a connection, and goes under its own id once there is one', async () => {
    const message = await sendAndLose();
    await press(strings.common.retry);
    expect(reported()).toEqual([noConnection, unconfirmed]);
    expect(transcript()).toHaveTextContent('run the tests');

    await comeBack();
    await press(strings.common.retry);
    expect(sent('session.send')).toEqual([message]);
    expect(reported()).toEqual([]);
  });

  it('stays when its Retry is refused, which only says why', async () => {
    const message = await sendAndLose();
    await comeBack();
    await press(strings.common.retry);
    await refuse('session.send', 'device_offline', 'the device is offline');
    expect(reported()).toEqual([expect.stringContaining(strings.errors.deviceOffline), unconfirmed]);
    expect(transcript()).toHaveTextContent('run the tests');
    expect(delivery()).toBe(strings.composer.deliveryUnconfirmed);

    await press(strings.common.retry);
    expect(sent('session.send')).toEqual([message, message]);
    expect(reported()).toEqual([]);
  });

  it('goes, words and all, when the person gives it up', async () => {
    await sendAndLose();
    const strip = screen.getByRole('alert');
    await act(async () => {
      fireEvent.click(within(strip).getByRole('button', { name: strings.common.dismiss }));
    });
    expect(reported()).toEqual([]);
    expect(transcript()).not.toHaveTextContent('run the tests');
  });

  it('is nothing to ask about any more once the device shows that it has it', async () => {
    const { id } = await sendAndLose();
    await comeBack();
    const [echo] = numbered({ ...asked(id, 'run the tests'), seq: 2 });
    await answer('session.subscribe', { session: idle, events: [echo], resync: false });
    expect(transcript()).toHaveTextContent('run the tests');
    expect(delivery()).toBeNull();
    expect(reported()).toEqual([]);
  });
});
