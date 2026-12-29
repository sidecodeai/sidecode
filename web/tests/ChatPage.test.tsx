/**
 * `docs/DESIGN.md` § "The composer": every change made from the model card is
 * drawn the moment it is made, and the device's reply confirms it or a refusal
 * puts the previous value back. The card never waits for the round trip —
 * except on a session a terminal shares, where A40 has it follow the terminal
 * rather than run ahead of it.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { ChatPage } from '../src/features/chat/ChatPage';
import { useChat, type ChatSession } from '../src/stores/chat';
import { addOptimistic, emptyTimeline } from '../src/stores/timeline';
import { useConnection } from '../src/stores/connection';
import { useDevices } from '../src/stores/devices';
import { useOutbox, type PendingSend } from '../src/stores/outbox';
import { keyOf, useSessions } from '../src/stores/sessions';
import { RequestError } from '../src/lib/ws';
import { strings } from '../src/strings';
import { claudeAgent, codexAgent, devices as deviceFixtures } from '../mock/fixtures';
import type { Session, SessionActivity } from '../src/protocol/types';
import { labelled } from './choice';
import { asked, said, timelineOf } from './timelineItems';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

// jsdom has no scrolling, and the timeline scrolls itself to the latest row on
// mount. Stubbed the way `Timeline.test.tsx` stubs it.
const nativeScrollTo = HTMLElement.prototype.scrollTo;

beforeAll(() => {
  HTMLElement.prototype.scrollTo = function scrollToStub(this: HTMLElement) {
    // Nothing to scroll: this suite is about the composer, not the timeline.
  } as HTMLElement['scrollTo'];
});

afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const device = { ...deviceFixtures[0]!, device_id: 'dev-mac', agents: [codexAgent] };

const session: Session = {
  session_id: 'ses-card',
  device_id: 'dev-mac',
  agent: 'codex',
  title: 'Tidy the parser',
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
};

const key = keyOf(session);
const stored = (): Session | undefined => useSessions.getState().sessions[key];

/** The conversation as `open()` leaves it once its newest page is read. */
const opened = (over: Partial<ChatSession> = {}): ChatSession => ({
  key,
  deviceId: session.device_id,
  sessionId: session.session_id,
  timeline: emptyTimeline(),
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
  ...over,
});

/** Where the page went, for a page this suite does not draw. */
function Elsewhere() {
  const { pathname, search } = useLocation();
  return <output>{pathname + search}</output>;
}

function renderChat(path = `/sessions/${session.device_id}/${session.session_id}`) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
        <Route path="*" element={<Elsewhere />} />
      </Routes>
    </MemoryRouter>,
  );
}

/** Holds the device's answer to a change back; the function returned refuses it. */
function setLater(): (error: Error) => void {
  let refuse: (error: Error) => void = () => undefined;
  rpcMock.mockReturnValue(
    new Promise((_resolve, reject) => {
      refuse = reject;
    }),
  );
  return (error) => refuse(error);
}

/** Opens the model card and presses the speed toggle inside it. */
async function toggleSpeed() {
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: labelled(strings.composer.modelCard) }));
  await user.click(
    screen.getByRole('button', {
      name: strings.composer.speed(strings.composer.speedStandard),
    }),
  );
}

beforeEach(() => {
  rpcMock.mockReset();
  useSessions.setState({ sessions: { [key]: session }, loaded: true, agentFilter: null });
  useDevices.setState({ devices: [device], loaded: true, updateErrors: {} });
  useChat.setState({ sessions: {} });
  useOutbox.setState({ pending: {} });
  // Never 'open', so the page does not try to subscribe over the mocked socket.
  useConnection.setState({ status: 'closed' });
});

describe('the model card writes before the device answers', () => {
  it('lights the tier before the request resolves', async () => {
    rpcMock.mockReturnValue(new Promise(() => undefined));
    renderChat();
    await toggleSpeed();

    expect(rpcMock).toHaveBeenCalledWith('session.set', {
      session_id: session.session_id,
      speed: 'priority',
    });
    expect(stored()?.speed).toBe('priority');
  });

  it('puts the previous value back when the device refuses', async () => {
    rpcMock.mockRejectedValue(new Error('the agent is busy'));
    renderChat();
    await toggleSpeed();

    await waitFor(() => expect(stored()?.speed).toBeNull());
    expect(await screen.findByText('the agent is busy')).toBeInTheDocument();
  });

  it('keeps a session.updated that landed in between', async () => {
    const refuse = setLater();
    renderChat();
    await toggleSpeed();

    // What the socket does with a `/model` typed in the terminal meanwhile.
    const updated = { ...session, model: 'gpt-5.4', updated_at: 3 };
    act(() => useSessions.getState().upsert(updated));
    refuse(new Error('too late'));

    expect(await screen.findByText('too late')).toBeInTheDocument();
    expect(stored()).toEqual(updated);
  });

  it('goes back on a session whose line under the title kept changing', async () => {
    const refuse = setLater();
    renderChat();
    await toggleSpeed();

    // A73: a new summary object every two seconds while a turn runs.
    const line: SessionActivity = { kind: 'step', tool_kind: 'shell', text: 'pytest -x', at: 3 };
    act(() => useSessions.getState().setActivity(session.device_id, session.session_id, line));
    refuse(new Error('the agent is busy'));

    expect(await screen.findByText('the agent is busy')).toBeInTheDocument();
    expect(stored()).toEqual({ ...session, activity: line });
  });
});

/**
 * A40 — a session a terminal shares. The device may have to type the change
 * into that terminal, so the card follows the reply rather than running ahead
 * of the screen beside it, and a refusal is shown in the device's own words.
 * `docs/DESIGN.md` § "The composer" → "The device types into a Claude
 * terminal".
 */
describe('the model card on a shared session waits for the terminal', () => {
  const attached: Session = {
    ...session,
    control: 'shared',
    origin: 'terminal',
    effort: 'medium',
  };

  const shareSession = () => {
    useSessions.setState({ sessions: { [key]: attached }, loaded: true, agentFilter: null });
  };

  it('leaves the value alone until the device answers', async () => {
    let answer: (result: { session: Session }) => void = () => undefined;
    rpcMock.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    shareSession();
    renderChat();
    await toggleSpeed();

    expect(rpcMock).toHaveBeenCalledWith('session.set', {
      session_id: session.session_id,
      speed: 'priority',
    });
    // The terminal has not taken it yet, so neither has the card.
    expect(stored()?.speed).toBeNull();

    answer({ session: { ...attached, speed: 'priority' } });
    await waitFor(() => expect(stored()?.speed).toBe('priority'));
  });

  it('says the terminal is busy in the words the device used', async () => {
    rpcMock.mockRejectedValue(
      new RequestError({ code: 'conflict', message: 'the terminal is busy; try again in a moment' }),
    );
    shareSession();
    renderChat();
    await toggleSpeed();

    expect(
      await screen.findByText('the terminal is busy; try again in a moment'),
    ).toBeInTheDocument();
    // Nothing was guessed on the way out, so nothing has to be put back.
    expect(stored()?.speed).toBeNull();
  });
});

/**
 * A42 — Stop on a Claude Code terminal the device is attached to. The shim's
 * pseudo-terminal takes a typed Escape, so the channel carries the interrupt
 * and the round button is Stop by the same flag it reads for a daemon. The one
 * thing the keystroke cannot do is talk over a prompt, and that refusal is the
 * device's own sentence rather than the app's canned one.
 */
describe('Stop on an attached Claude terminal', () => {
  const attachedClaude: Session = {
    ...session,
    agent: 'claude',
    control: 'shared',
    origin: 'terminal',
    state: 'running',
    model: 'claude-sonnet-4-5',
    permission_mode: 'acceptEdits',
    turn: { turn_id: 'trn-1', started_at: Date.now() },
  };

  /**
   * Stop reaches the device through the open conversation, which the page
   * only opens over a live socket. This suite has none, so the conversation
   * is put in the store the way `open()` would leave it.
   */
  const shareRunning = () => {
    useSessions.setState({
      sessions: { [key]: attachedClaude },
      loaded: true,
      agentFilter: null,
    });
    useDevices.setState({
      devices: [{ ...device, agents: [claudeAgent] }],
      loaded: true,
      updateErrors: {},
    });
    useChat.setState({ sessions: { [key]: opened() } });
  };

  const pressStop = async () => {
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: strings.compose.stop }));
  };

  const { open, close } = useChat.getState();
  afterEach(() => {
    useChat.setState({ open, close });
  });

  it('asks the device to stop the turn the terminal started', async () => {
    rpcMock.mockResolvedValue({});
    shareRunning();
    renderChat();
    await pressStop();

    expect(rpcMock).toHaveBeenCalledWith('session.stop', { session_id: session.session_id });
  });

  it('says so from the press to the end of the turn', async () => {
    // Connected, with the conversation already open.
    useChat.setState({ open: vi.fn(), close: vi.fn() });
    useConnection.setState({ status: 'open' });
    rpcMock.mockImplementation((type: string) =>
      type === 'session.stop' ? Promise.resolve({}) : new Promise(() => undefined),
    );
    shareRunning();
    renderChat();
    const stopping = () => screen.queryByRole('button', { name: strings.compose.stopping });

    await pressStop();
    await act(async () => undefined);
    expect(rpcMock).toHaveBeenCalledWith('session.stop', { session_id: session.session_id });
    expect(stopping()).toBeInTheDocument();

    act(() =>
      useSessions.setState({ sessions: { [key]: { ...attachedClaude, state: 'idle', turn: null } } }),
    );
    expect(stopping()).toBeNull();
  });

  it('says an open prompt has to be answered, in the device\'s words', async () => {
    rpcMock.mockRejectedValue(
      new RequestError({ code: 'conflict', message: 'answer the prompt first' }),
    );
    shareRunning();
    renderChat();
    await pressStop();

    expect(await screen.findByText('answer the prompt first')).toBeInTheDocument();
    // The canned conflict sentence would send the reader to Take over, which
    // a shared session does not even offer.
    expect(screen.queryByText(strings.errors.conflictTerminal)).not.toBeInTheDocument();
  });
});

/**
 * A35, §8 rule 17 — a session whose `resume` is set says so over its composer,
 * and both actions go to the device that holds the resume. `docs/DESIGN.md`
 * § "Paused by the usage limit".
 */
describe('the pending resume over the composer', () => {
  const at = (): number => Date.now() + 90 * 60_000;

  const paused = (): Session => ({
    ...session,
    resume: { at: at(), estimated: false, attempts: 0, window_minutes: 300 },
  });

  it('draws nothing while the session has no resume', () => {
    renderChat();
    expect(screen.queryByText(new RegExp(strings.chat.pausedByLimit))).toBeNull();
  });

  it('sits in the dock, over the composer, while one is pending', () => {
    useSessions.setState({ sessions: { [key]: paused() }, loaded: true, agentFilter: null });
    renderChat();

    const notice = screen.getByText(new RegExp(strings.chat.pausedByLimit)).closest('[role="status"]');
    const dock = document.querySelector('.chat-dock');
    expect(dock).toContainElement(notice as HTMLElement);
    const field = dock?.querySelector('textarea');
    expect(notice?.compareDocumentPosition(field as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it('cancels the resume on the device and keeps what it answered', async () => {
    const user = userEvent.setup();
    useSessions.setState({ sessions: { [key]: paused() }, loaded: true, agentFilter: null });
    rpcMock.mockResolvedValue({ session: { ...session, resume: null } });
    renderChat();

    await user.click(screen.getByRole('button', { name: strings.chat.resumeCancel }));

    expect(rpcMock).toHaveBeenCalledWith('session.resume_cancel', {
      session_id: session.session_id,
    });
    await waitFor(() => expect(document.querySelector('.resume-notice')).toBeNull());
  });

  it('says so over the composer when the cancel fails', async () => {
    const user = userEvent.setup();
    useSessions.setState({ sessions: { [key]: paused() }, loaded: true, agentFilter: null });
    rpcMock.mockRejectedValue(new Error('the device is offline'));
    renderChat();

    await user.click(screen.getByRole('button', { name: strings.chat.resumeCancel }));

    const failure = await screen.findByRole('alert');
    expect(failure).toHaveTextContent('the device is offline');
    expect(failure.closest('.chat-dock')).not.toBeNull();
    // Nothing was guessed: the notice stays until the device says otherwise.
    expect(document.querySelector('.resume-notice')).not.toBeNull();

    await user.click(screen.getByRole('button', { name: strings.common.dismiss }));
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('moves the resume to the time the reader picked', async () => {
    const user = userEvent.setup();
    const wanted = new Date(Date.now() + 3 * 3_600_000);
    wanted.setSeconds(0, 0);
    const moved = { at: wanted.getTime(), estimated: false, attempts: 0 };
    useSessions.setState({ sessions: { [key]: paused() }, loaded: true, agentFilter: null });
    rpcMock.mockResolvedValue({ session: { ...session, resume: moved } });
    renderChat();

    await user.click(screen.getByRole('button', { name: strings.chat.resumeChange }));
    const field = screen.getByLabelText(strings.chat.resumeAt);
    await user.clear(field);
    await user.type(field, localValue(wanted));
    await user.click(screen.getByRole('button', { name: strings.chat.resumeSet }));

    await waitFor(() =>
      expect(rpcMock).toHaveBeenCalledWith('session.resume_set', {
        session_id: session.session_id,
        at: wanted.getTime(),
      }),
    );
    await waitFor(() => expect(stored()?.resume?.at).toBe(wanted.getTime()));
  });
});

/** What a `datetime-local` field must be typed with. */
function localValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** A new session has a page of its own, and starts on the computer of the one being read. */
describe('New session', () => {
  const press = () =>
    userEvent.setup().click(screen.getByRole('button', { name: strings.chat.newSession }));

  it('opens its page for the computer the conversation is on', async () => {
    renderChat();
    await press();
    expect(screen.getByRole('status')).toHaveTextContent('/sessions/new?device=dev-mac');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('is reached from a conversation that is gone as well', async () => {
    renderChat('/sessions/dev-mac/ses-gone');
    expect(screen.getByText(strings.errors.sessionMissing)).toBeInTheDocument();
    await press();
    expect(screen.getByRole('status')).toHaveTextContent('/sessions/new?device=dev-mac');
  });

  it('names no computer that is not there', async () => {
    renderChat('/sessions/dev-gone/ses-gone');
    await press();
    expect(screen.getByRole('status').textContent).toBe('/sessions/new');
  });
});

/** An address opened directly, or read anew, is ahead of the list: the socket brings that a moment later. */
describe('a conversation opened before the list of sessions has come', () => {
  beforeEach(() => useSessions.setState({ sessions: {}, loaded: false }));

  const main = () => document.querySelector('.chat-main') as HTMLElement;

  it('says that a session is gone only once the list is there without it', () => {
    renderChat('/sessions/dev-mac/ses-gone');

    expect(screen.queryByText(strings.errors.sessionMissing)).toBeNull();
    expect(main().querySelector(':scope > .loading')).not.toBeNull();
    // The sidebar is there from the start.
    expect(screen.getByRole('button', { name: strings.chat.newSession })).toBeInTheDocument();

    act(() => useSessions.getState().replaceAll([session]));
    expect(screen.getByText(strings.errors.sessionMissing)).toBeInTheDocument();
    expect(main().querySelector('.loading')).toBeNull();
  });

  it('becomes the conversation when the list has it, with the way back where it was', () => {
    renderChat();
    const back = () => within(main()).getByRole('link', { name: strings.nav.backToSessions });
    expect(back()).toHaveAttribute('href', '/sessions');
    expect(back().parentElement).toHaveClass('chat-header');

    act(() => useSessions.getState().replaceAll([session]));
    expect(screen.queryByText(strings.errors.sessionMissing)).toBeNull();
    expect(within(main()).getByText(session.title)).toBeInTheDocument();
    expect(back().parentElement).toHaveClass('chat-header');
  });

  it('waits for the first of its rows where it waited for the list, as one wait', () => {
    renderChat();
    const waiting = main().querySelector(':scope > .loading');
    expect(waiting).not.toBeNull();

    // Another one would be out of sight again for as long as a wait is at first (`loading.css`).
    act(() => useSessions.getState().replaceAll([session]));
    expect(main().querySelector('.loading')).toBe(waiting);

    act(() => useChat.setState({ sessions: { [key]: opened() } }));
    expect(main().querySelector('.loading')).toBeNull();
  });
});

/** The rows come with the newest page, and the line that closes them comes with the rows. */
describe('a conversation whose newest page has not come', () => {
  const running: Session = {
    ...session,
    state: 'running',
    turn: { turn_id: 'trn-1', started_at: Date.now() },
  };
  const reading = { subscription: 'pending', historyLoading: true, historyLoaded: false } as const;
  const hold = (over: Partial<ChatSession>) =>
    act(() => useChat.setState({ sessions: { [key]: opened(over) } }));

  const waiting = () => document.querySelector('.chat-main > .loading');
  const lastLine = () => document.querySelector('.status-line');

  beforeEach(() => useSessions.setState({ sessions: { [key]: running }, loaded: true }));

  it('is an empty place, with no word of older messages or of what the agent is doing', () => {
    renderChat();
    hold(reading);
    expect(waiting()).not.toBeNull();
    expect(lastLine()).toBeNull();
    expect(screen.queryByText(strings.chat.loadingHistory)).toBeNull();
    expect(screen.queryByText(strings.chat.emptyTimeline)).toBeNull();

    // What the agent says meanwhile waits for the page that comes over it.
    const live = said('a2', 'Reading on');
    hold({ ...reading, subscription: 'live', timeline: timelineOf(live) });
    expect(waiting()).not.toBeNull();
    expect(screen.queryByText('Reading on')).toBeNull();
    expect(lastLine()).toBeNull();

    hold({ timeline: timelineOf(asked('u1', 'read the parser'), live) });
    expect(waiting()).toBeNull();
    const rows = document.querySelector('.timeline-inner') as HTMLElement;
    expect(rows).toHaveTextContent(/read the parser.*Reading on/);
    expect(rows.lastElementChild).toBe(lastLine());
  });

  it('keeps a message in sight that was just sent, from the press to the page', () => {
    renderChat();
    const sent = { id: 'send-1', text: 'start with the parser', attachments: [], at: Date.now() };
    hold({ ...reading, timeline: addOptimistic(emptyTimeline(), sent) });
    expect(screen.getByText('start with the parser')).toBeInTheDocument();
    expect(waiting()).toBeNull();
    expect(lastLine()).not.toBeNull();

    // The device has it now, and the page is still on its way.
    hold({ ...reading, timeline: timelineOf(asked('send-1', 'start with the parser')) });
    expect(screen.getByText('start with the parser')).toBeInTheDocument();
    expect(waiting()).toBeNull();
  });

  it('asks nobody to begin once it turns out empty with the agent at work', () => {
    useChat.setState({ sessions: { [key]: opened() } });
    renderChat();
    expect(screen.queryByText(strings.chat.emptyTimeline)).toBeNull();
    expect(lastLine()).not.toBeNull();

    act(() => useSessions.setState({ sessions: { [key]: session } }));
    expect(screen.getByText(strings.chat.emptyTimeline)).toBeInTheDocument();
    expect(lastLine()).toBeNull();
  });
});

/** Nobody knows then what goes on, so the page says it: once to look at, and once to hear. */
describe('the connection lost under a conversation', () => {
  const lose = () => act(() => useConnection.setState({ status: 'reconnecting', lostSince: Date.now() }));
  const strip = () => document.querySelector<HTMLElement>('.dock-notice.reconnecting');
  /** Where a screen reader finds the sentence. */
  const heard = () =>
    screen.queryAllByText(strings.connection.offline).filter((words) => !words.closest('[aria-hidden]'));

  afterEach(() => useConnection.setState({ lostSince: null }));

  it('is said over the composer, above what else is, until it is back', () => {
    useChat.setState({ sessions: { [key]: opened() } });
    useSessions.setState({
      sessions: { [key]: { ...session, resume: { at: Date.now() + 3_600_000, estimated: false, attempts: 0 } } },
    });
    renderChat();
    expect(strip()).toBeNull();
    const places = [...document.querySelectorAll('[aria-live]')];

    lose();
    expect(strip()).toHaveTextContent(strings.connection.offline);
    expect(strip()?.querySelector('.spinner')).not.toBeNull();
    // The dock grows upwards: a strip over the others leaves them where they are.
    expect(strip()?.parentElement).toHaveClass('dock-notices');
    expect(strip()?.nextElementSibling).toHaveClass('resume-notice');
    // A screen reader hears what changes in a place it knows, and the strip is news to it.
    expect(heard()).toHaveLength(1);
    expect(places).toContain(heard()[0]);

    act(() => useConnection.setState({ status: 'open', lostSince: null }));
    expect(strip()).toBeNull();
    expect(heard()).toHaveLength(0);
  });

  it('is said over the composer alone while the first rows are waited for', () => {
    renderChat();
    lose();
    expect(strip()).not.toBeNull();
    expect(document.querySelector('.chat-main > .loading')).not.toHaveTextContent(strings.connection.offline);
    expect(heard()).toHaveLength(1);
  });

  it('is said under the spinner while there is no composer yet', () => {
    useSessions.setState({ sessions: {}, loaded: false });
    renderChat();
    lose();
    expect(strip()).toBeNull();
    expect(document.querySelector('.chat-main > .loading')).toHaveTextContent(strings.connection.offline);
    expect(heard()).toHaveLength(1);
  });
});

/** The page's notices are strips of one kind, in the dock over the composer. */
describe('a message nobody confirmed', () => {
  const unconfirmed: PendingSend = {
    id: 'send-1',
    sessionKey: key,
    sessionId: session.session_id,
    text: 'try again',
    attachments: [],
    mode: 'auto',
    at: 1,
    error: 'timeout',
  };

  it('is said in the dock, and dismissed there', async () => {
    useOutbox.setState({ pending: { [unconfirmed.id]: unconfirmed } });
    renderChat();

    const notice = screen.getByRole('alert');
    expect(notice).toHaveTextContent(strings.composer.deliveryUnconfirmed);
    expect(notice.closest('.chat-dock')).not.toBeNull();
    expect(screen.getByRole('button', { name: strings.common.retry })).toBeInTheDocument();

    await userEvent.setup().click(screen.getByRole('button', { name: strings.common.dismiss }));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(useOutbox.getState().pending).toEqual({});
  });
});

/**
 * `docs/DESIGN.md` § "When the history cannot be read": the page says why a
 * conversation could not be read, never that it is empty, and asks again by
 * itself when its device comes online.
 */
describe('a conversation that could not be read', () => {
  const realRetry = useChat.getState().retry;
  const retry = vi.fn();

  const failed = (over: Partial<ChatSession> = {}) => {
    useChat.setState({
      retry,
      sessions: {
        [key]: opened({
          historyHasMore: true,
          historyLoaded: false,
          error: strings.errors.deviceOffline,
          ...over,
        }),
      },
    });
  };

  beforeEach(() => {
    retry.mockReset();
    useDevices.setState({ devices: [{ ...device, online: false }], loaded: true, updateErrors: {} });
    failed();
  });

  afterEach(() => {
    useChat.setState({ retry: realRetry });
  });

  it('says why, with a Retry, and never that there are no messages', async () => {
    renderChat();

    expect(await screen.findByText(strings.errors.deviceOffline)).toBeInTheDocument();
    expect(screen.queryByText(strings.chat.emptyTimeline)).not.toBeInTheDocument();

    await userEvent.setup().click(screen.getByRole('button', { name: strings.common.retry }));
    expect(retry).toHaveBeenCalledWith(key);
  });

  it('says once that the device is offline, under the rows it kept as well', () => {
    renderChat();
    const transcript = document.querySelector('.timeline-inner') as HTMLElement;
    const heard = () => transcript.querySelectorAll('[role="status"], [role="alert"], [aria-live]');
    expect(transcript.textContent).toBe(strings.errors.deviceOffline + strings.common.retry);
    expect(heard()).toHaveLength(1);

    const kept = { timeline: timelineOf(said('a1', 'It is fixed')) };
    act(() => failed(kept));
    expect(transcript).toHaveTextContent(strings.errors.deviceOffline);
    expect(transcript).not.toHaveTextContent(strings.steps.offline(device.name));

    act(() => useChat.setState({ sessions: { [key]: opened(kept) } }));
    expect(transcript).not.toHaveTextContent(strings.errors.deviceOffline);
    expect(transcript.lastElementChild).toHaveTextContent(strings.steps.offline(device.name));
  });

  it('asks again by itself when the device comes online', async () => {
    renderChat();
    await screen.findByText(strings.errors.deviceOffline);
    expect(retry).not.toHaveBeenCalled();

    act(() => useDevices.setState({ devices: [{ ...device, online: true }] }));

    await waitFor(() => expect(retry).toHaveBeenCalledWith(key));
    expect(retry).toHaveBeenCalledTimes(1);
  });
});
