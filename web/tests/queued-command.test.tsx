/**
 * A85 — a slash command sent while a turn runs. It goes into the queue as the line it is, and an entry of
 * the queue that is a command, or is made one, is edited like any other: through the page and the real
 * chat, outbox and drafts stores, down to what leaves for the device. Which command waits is in
 * `fixtures/interface/app-commands.json`; what the list says of it is in `CommandMenu.test.tsx`.
 */
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { claudeAgent, codexAgent, commandsFor, devices as deviceFixtures } from '../mock/fixtures';
import { lineRefusal } from '../src/features/chat/agentLine';
import { MAX_CARRIED, type AttachmentDraft } from '../src/features/chat/attachments';
import { ChatPage } from '../src/features/chat/ChatPage';
import { RequestError } from '../src/lib/ws';
import type { AgentInfo, QueuedMessage, Session, SessionEvent, SessionState } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { useCommands } from '../src/stores/commands';
import { useDevices } from '../src/stores/devices';
import { useDrafts } from '../src/stores/drafts';
import { useOutbox } from '../src/stores/outbox';
import { useSessions } from '../src/stores/sessions';
import { signOut } from '../src/stores/signOut';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, KEY, session } from './inputHistoryChat';
import { pressClock } from './pressClock';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({ rpc: rpcMock, getSocket: () => null, setSocket: () => undefined }));

const nativeScrollTo = HTMLElement.prototype.scrollTo;
beforeAll(() => {
  // jsdom does not scroll; this is about the composer.
  HTMLElement.prototype.scrollTo = (() => undefined) as HTMLElement['scrollTo'];
});
afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

/** The same agent on a device from before A85, which refuses a command while a turn runs. */
const older: AgentInfo = {
  ...codexAgent,
  capabilities: codexAgent.capabilities.filter((one) => one !== 'queue_commands'),
};
const QUEUE: QueuedMessage[] = [
  { id: 'q-1', text: '/Review the auth change', ts: 1_000 },
  { id: 'q-2', text: 'Then run the full test suite.', ts: 2_000 },
];
const file = (name: string): AttachmentDraft => ({ name, mime: 'text/plain', size: 1, data_base64: 'eA==' });

let user: UserEvent;
let clock: ReturnType<typeof pressClock>;

interface Opened {
  agent?: AgentInfo;
  state?: SessionState;
  control?: Session['control'];
}

/** The page of a session whose turn runs, with an agent that steers. */
function open({ agent = codexAgent, state = 'running', control = 'remote' }: Opened = {}) {
  useDevices.setState({
    devices: [{ ...deviceFixtures[0]!, device_id: session.device_id, agents: [agent] }],
    loaded: true,
  });
  useSessions.setState({ sessions: { [KEY]: { ...session, agent: agent.agent, state, control } }, loaded: true });
  useCommands.setState({
    entries: { [session.session_id]: { commands: commandsFor(agent.agent), at: Date.now(), loading: false } },
  });
  return render(
    <MemoryRouter initialEntries={[`/sessions/${KEY}`]}>
      <Routes>
        <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

const press = async (name: string) => {
  clock.later();
  await user.click(screen.getByRole('button', { name }));
};
const write = (text: string) => fireEvent.change(field(), { target: { value: text } });
const attach = (...names: string[]) => act(() => void useDrafts.getState().addAttachments(KEY, names.map(file)));
const attached = () => [...document.querySelectorAll('.composer-file .file-name')].map((name) => name.textContent);
const strip = () => screen.queryByText(strings.composer.editingQueued);
/** What stands in the conversation as sent. */
const inConversation = () => [...document.querySelectorAll('.timeline .user-bubble')].map((bubble) => bubble.textContent);
/** Up next over the field, while so many wait there. */
const upNext = (count: number) => screen.queryByRole('button', { name: strings.composer.upNextCount(count) });
/** It stands in the conversation once, and nothing of it is on its way, waits, or is there to be sent again. */
function ranOnce(text: string): void {
  expect(inConversation()).toEqual([text]);
  expect(screen.queryByText(strings.chat.sending)).toBeNull();
  expect(upNext(1)).toBeNull();
  expect(useChat.getState().sessions[KEY]?.timeline.optimistic).toEqual([]);
  expect(useOutbox.getState().pending).toEqual({});
  expect(screen.queryByRole('button', { name: strings.common.retry })).toBeNull();
}
/** What was asked of the device, in full. */
const asked = (type: string) => rpcMock.mock.calls.filter(([name]) => name === type).map(([, params]) => params);
const line = (text: string, rest: object = { mode: 'queue' }) => ({ session_id: session.session_id, text, ...rest });
/** The id a request went out under. */
const idOf = (at: number, type = 'session.send') =>
  (rpcMock.mock.calls.filter(([name]) => name === type)[at]?.[2] as { id: string }).id;
const chat = () => useChat.getState().sessions[KEY]!;
/** The device tells of this next. */
const happens = (event: Partial<SessionEvent>) =>
  act(() => {
    const told = { seq: chat().timeline.lastSeq + 1, ts: 1, ...event } as SessionEvent;
    useChat.getState().ingestEvent(session.session_id, told, session.device_id);
  });
const ranAs = (id: string, text: string): Partial<SessionEvent> => ({
  kind: 'user_message',
  block_id: id,
  text,
  source: 'remote',
});
/** Opens Up next and takes the words of an entry of it back into the field. */
async function edit(text: string): Promise<void> {
  await press(strings.composer.upNextCount(chat().queue.length));
  await press(text);
  await waitFor(() => expect(strip()).toBeInTheDocument());
}
const TAKEN = { accepted: 'queued', queued_id: 'q-new' };
type Answer = () => Promise<unknown>;
const no = (code: string, message = ''): Answer => () => Promise.reject(new RequestError({ code, message }));
/** The device answers a request of this kind with this, and others as `rest` says. */
const answers = (how: Answer, kind = 'session.send', rest: Record<string, Answer> = {}) =>
  rpcMock.mockImplementation((type: string) => (type === kind ? how : rest[type])?.() ?? Promise.resolve({}));
const refuses = (code: string, message = '', kind = 'session.send') => answers(no(code, message), kind);
/** It answers one only when it is told to. */
function answersLater(kind = 'session.send', rest: Record<string, Answer> = {}) {
  let settle: { give: (answer: unknown) => void; refuse: (why: RequestError) => void } | undefined;
  answers(() => new Promise((give, refuse) => (settle = { give, refuse })), kind, rest);
  return {
    give: (answer: unknown = TAKEN) => act(async () => settle?.give(answer)),
    refuse: (code: string, message = '') => act(async () => settle?.refuse(new RequestError({ code, message }))),
  };
}

interface Way {
  does: string;
  names: string[];
  /** What the device tells first where that stops the turn. */
  first: Partial<SessionEvent>[];
  /** What runs is shown before the queue comes without it, as a message can be in an attached session. */
  shownFirst?: boolean;
}
const STOPS: Omit<Way, 'does'> = {
  names: [strings.compose.more, strings.compose.now],
  first: [
    { kind: 'turn_completed', turn_id: 't-1', stop_reason: 'interrupted', duration_ms: 1 },
    { kind: 'status', state: 'idle' },
  ],
};
/** The ways to send while a turn runs. */
const WAYS: Way[] = [
  { does: 'waits for the turn', names: [strings.compose.send], first: [] },
  { does: 'stops the turn', ...STOPS },
  { does: 'stops the turn and is shown first', ...STOPS, shownFirst: true },
];
/** By each the queue takes the command and runs it, which are three events. The answer comes behind `at` of them. */
const ANSWERED = WAYS.flatMap((way) => [0, 1, 2, 3].map((at) => ({ ...way, at })));
type Answered = (typeof ANSWERED)[number];
const places = () =>
  `${inConversation().length} in the conversation, ${upNext(1) ? 1 : 0} in Up next${strip() ? ', and in the field' : ''}`;
/** Tells of those three, and answers. Returns where the command stood after each. */
async function goesByTheQueue(id: string, { at, shownFirst }: Answered, answer: () => Promise<void>) {
  const without: Partial<SessionEvent> = { kind: 'queue', pending: [] };
  const row = ranAs(id, '/compact');
  const told: Partial<SessionEvent>[] = [
    { kind: 'queue', pending: [{ id, text: '/compact', ts: 3_000 }] },
    ...(shownFirst ? [row, without] : [without, row]),
  ];
  const steps: (() => unknown)[] = told.map((event) => () => happens(event));
  steps.splice(at, 0, answer);
  const seen: string[] = [];
  for (const step of steps) {
    await step();
    seen.push(places());
  }
  return seen;
}
/** Where it should stand then. The answer changes that only when it is the first to say that the command waits. */
function inTurn({ at, shownFirst }: Answered): string[] {
  const waits = '0 in the conversation, 1 in Up next';
  const ran = '1 in the conversation, 0 in Up next';
  const told = [waits, shownFirst ? ran : '0 in the conversation, 0 in Up next', ran];
  return [...told.slice(0, at), told[Math.max(at - 1, 0)]!, ...told.slice(at)];
}

beforeEach(() => {
  clock = pressClock();
  user = userEvent.setup();
  rpcMock.mockReset();
  answers(() => Promise.resolve(TAKEN));
  useOutbox.setState({ pending: {} });
  hold([], { queue: QUEUE });
});

describe('a command sent while a turn runs', () => {
  it('goes into the queue as the line it was typed as, even behind a steering agent, without the files', async () => {
    open();
    attach('trace.log');
    write(' /Review the auth change\n');
    await press(strings.compose.send);
    expect(asked('session.send')).toEqual([line('/Review the auth change')]);
    expect(asked('session.command')).toEqual([]);
    expect(field()).toHaveValue('');
    expect(attached()).toEqual(['trace.log']);
  });

  it('is one row, under the id it was sent with: on its way, then in Up next, then where it ran', async () => {
    const device = answersLater();
    open();
    write('/Review the auth change');
    await press(strings.compose.send);
    expect(inConversation()).toEqual(['/Review the auth change']);

    const id = idOf(0);
    await device.give();
    happens({ kind: 'queue', pending: [{ id, text: '/Review the auth change', ts: 3_000 }] });
    expect(inConversation()).toEqual([]);
    await press(strings.composer.upNextCount(1));
    expect(screen.getByRole('button', { name: '/Review the auth change' })).toBeInTheDocument();

    happens({ kind: 'queue', pending: [] });
    happens(ranAs(id, '/review the auth change'));
    expect(inConversation()).toEqual(['/review the auth change']);
  });

  it.each(ANSWERED)('is in one place at a time where it $does, answered behind $at', async (way) => {
    hold([]);
    const device = answersLater();
    open();
    write('/compact');
    for (const name of way.names) await press(name);
    way.first.forEach(happens);
    expect(places()).toBe('1 in the conversation, 0 in Up next');
    expect(screen.getByText(strings.chat.sending)).toBeInTheDocument();
    expect(await goesByTheQueue(idOf(0), way, device.give)).toEqual(inTurn(way));
    ranOnce('/compact');
  });

  it.each(['before', 'behind'])('is one row in a terminal, where it runs at once, answered %s that', async (when) => {
    hold([]);
    const device = answersLater();
    open({ agent: claudeAgent, control: 'shared' });
    write('/compact');
    await press(strings.compose.more);
    await press(strings.compose.now);
    const row = ranAs(idOf(0), '/compact');
    if (when === 'behind') happens(row);
    await device.give({ accepted: 'sent' });
    expect(inConversation()).toEqual(['/compact']);
    if (when === 'before') happens(row);
    ranOnce('/compact');
  });

  it('stops the turn and runs, where a message would stop it and be sent', async () => {
    open();
    write('/compact');
    await press(strings.compose.more);
    await press(strings.compose.now);
    expect(asked('session.send')).toEqual([line('/compact', { mode: 'interrupt' })]);
    expect(asked('session.command')).toEqual([]);
  });

  it('is asked of the device at once where the device answers it itself', async () => {
    open();
    write('/status');
    await press(strings.compose.send);
    expect(asked('session.command')).toEqual([{ session_id: session.session_id, name: 'status' }]);
    expect(asked('session.send')).toEqual([]);
  });

  it('comes back into the field with the device’s reason when it is refused', async () => {
    refuses('bad_request', '/compact takes no argument');
    open();
    write('/compact now');
    await press(strings.compose.send);
    expect(await screen.findByRole('alert')).toHaveTextContent('/compact takes no argument');
    expect(field()).toHaveValue('/compact now');
    expect(inConversation()).toEqual([]);
  });

  it('is sent again under the same id when nobody could say whether it arrived', async () => {
    refuses('timeout');
    open();
    write('/compact');
    await press(strings.compose.send);
    answers(() => Promise.resolve(TAKEN));
    await user.click(await screen.findByRole('button', { name: strings.common.retry }));
    await waitFor(() => expect(asked('session.send')).toEqual([line('/compact'), line('/compact')]));
    expect(idOf(1)).toBe(idOf(0));
  });

  it('is not sent to a device that cannot hold it, by either way of sending', async () => {
    open({ agent: older });
    for (const way of [[strings.compose.send], [strings.compose.more, strings.compose.now]]) {
      write('/compact');
      for (const name of way) await press(name);
      expect(screen.getByRole('alert')).toHaveTextContent(strings.commands.whileRunning);
      expect(field()).toHaveValue('/compact');
      write('');
    }
    expect(asked('session.send')).toEqual([]);
    expect(asked('session.command')).toEqual([]);
  });
});

/** A78: the message has its turn first, though none is under way yet. */
describe('a command behind a message whose files are on their way', () => {
  const film = { name: 'film.mp4', mime: 'video/mp4', size: 4, file: new File(['film'], 'film.mp4'), upload_id: 'f'.repeat(32) };
  /** Sends one, whose file the computer does not take before `arrive` is called. */
  async function behindOne(opened: Opened = {}) {
    hold([]);
    let arrive = (): void => undefined;
    const there = new Promise((resolve) => (arrive = () => resolve({ received: film.size })));
    answers(() => Promise.resolve(TAKEN), 'session.send', { 'device.upload': () => there });
    open({ ...opened, state: 'idle' });
    act(() => void useDrafts.getState().addAttachments(KEY, [film]));
    write('Cut the first minute');
    await press(strings.compose.send);
    expect(asked('device.upload')).toHaveLength(1);
    return { arrive: () => act(async () => arrive()) };
  }

  it('stands under it, leaves behind it and waits in Up next', async () => {
    const { arrive } = await behindOne();
    write('/comp');
    expect(screen.getByText(strings.commands.atTurnEnd)).toBeInTheDocument();
    write('/compact keep the plan');
    await press(strings.compose.send);
    expect(inConversation()).toEqual(['Cut the first minutefilm.mp44 B', '/compact keep the plan']);
    expect(screen.getByText(strings.chat.sending)).toBeInTheDocument();
    expect(field()).toHaveValue('');
    expect(asked('session.send')).toEqual([]);

    await arrive();
    await waitFor(() => expect(asked('session.send')).toHaveLength(2));
    expect(asked('session.send')).toMatchObject([{ text: 'Cut the first minute' }, line('/compact keep the plan')]);
    expect(asked('session.command')).toEqual([]);
    expect(inConversation()).toEqual([]);
    expect(upNext(2)).toBeInTheDocument();
  });

  it.each([
    { where: 'the device answers it itself', text: '/status', name: 'status', opened: {} },
    { where: 'the device cannot hold it', text: '/compact', name: 'compact', opened: { agent: older } },
  ])('runs at once where $where', async ({ text, name, opened }) => {
    await behindOne(opened);
    write(text);
    await press(strings.compose.send);
    expect(asked('session.command')).toEqual([{ session_id: session.session_id, name }]);
    expect(asked('session.send')).toEqual([]);
  });

  it('runs at once where the message is one of another conversation', async () => {
    hold([]);
    useOutbox.getState().add({
      id: 'm-1',
      sessionKey: 'dev/another',
      sessionId: 'another',
      text: 'Cut it',
      attachments: [film],
      mode: 'auto',
      at: 1,
      error: null,
    });
    open({ state: 'idle' });
    write('/compact');
    await press(strings.compose.send);
    expect(asked('session.command')).toEqual([{ session_id: session.session_id, name: 'compact' }]);
    expect(asked('session.send')).toEqual([]);
  });
});

/** Between turns it runs at once. The device shows that before it answers, which can take it longer than anybody waits. */
describe('a command that stands in the conversation before it is answered', () => {
  async function runs() {
    hold([]);
    const device = answersLater('session.command');
    open({ state: 'idle' });
    write('/compact');
    await press(strings.compose.send);
    happens(ranAs(idOf(0, 'session.command'), '/compact'));
    return device;
  }

  it('has run when the answer does not come', async () => {
    const device = await runs();
    await device.refuse('timeout', 'device did not reply in time');
    expect(screen.queryByRole('alert')).toBeNull();
    expect(field()).toHaveValue('');
    ranOnce('/compact');
  });

  it('is refused all the same when the device says so', async () => {
    const device = await runs();
    await device.refuse('internal', 'pi has no session to compact');
    expect(screen.getByRole('alert')).toHaveTextContent('pi has no session to compact');
    expect(field()).toHaveValue('/compact');
    ranOnce('/compact');
  });
});

/** The page takes the session for idle, and the device has begun a turn. */
describe('a command that meets a turn that has just begun', () => {
  const BUSY = 'wait for the turn to finish';
  const COMMAND = { session_id: session.session_id, name: 'compact', argument: 'keep the plan' };

  /** Sends one that the device refuses so. What it says of the line in the queue is told by what this returns. */
  async function meets(refusal: Answer, opened: Opened = {}) {
    hold([]);
    const device = answersLater('session.send', { 'session.command': refusal });
    open({ ...opened, state: 'idle' });
    write('/compact keep the plan');
    await press(strings.compose.send);
    expect(asked('session.command')).toEqual([COMMAND]);
    return device;
  }

  it.each(['remote', 'shared'] as const)('waits for it in the queue as the line it is, in a %s session', async (control) => {
    const device = await meets(no('conflict', BUSY), { control });
    expect(asked('session.send')).toEqual([line('/compact keep the plan')]);
    expect(places()).toBe('1 in the conversation, 0 in Up next');
    expect(field()).toHaveValue('');
    expect(screen.queryByRole('alert')).toBeNull();
    await device.give();
    expect(places()).toBe('0 in the conversation, 1 in Up next');
    expect(field()).toHaveValue('');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it.each(['conflict', 'bad_request'])('comes back once where that is refused with %s too, and says why', async (code) => {
    const device = await meets(no('conflict', BUSY));
    await device.refuse(code, 'the terminal is busy');
    expect(screen.getByRole('alert')).toHaveTextContent('the terminal is busy');
    expect(screen.queryByText(BUSY)).toBeNull();
    expect(field()).toHaveValue('/compact keep the plan');
    expect(places()).toBe('0 in the conversation, 0 in Up next');
    expect(asked('session.command')).toHaveLength(1);
    expect(asked('session.send')).toHaveLength(1);
  });

  it.each([
    { where: 'the device cannot hold it', refusal: no('conflict', BUSY), opened: { agent: older }, says: BUSY },
    { where: 'it is refused for itself', refusal: no('bad_request', 'no such plan'), says: 'no such plan' },
    { where: 'nobody can say whether it ran', refusal: no('timeout'), says: strings.errors.timeout },
    {
      where: 'the terminal it was typed into may have run it',
      refusal: no('conflict', 'the terminal did not answer in time'),
      opened: { agent: claudeAgent, control: 'shared' } as const,
      says: 'the terminal did not answer in time',
    },
  ])('is not sent again where $where', async ({ refusal, opened, says }) => {
    await meets(refusal, opened);
    expect(asked('session.send')).toEqual([]);
    expect(screen.getByRole('alert')).toHaveTextContent(says);
    expect(field()).toHaveValue('/compact keep the plan');
  });
});

/**
 * A `conflict` over a message is about who has the session. Over a command it is about what was in the way of
 * it, which only the device knows (A40).
 */
describe('a conflict', () => {
  const WHY = 'answer the prompt first';
  const interrupt = async () => {
    await press(strings.compose.more);
    await press(strings.compose.now);
  };

  it.each([
    { sent: 'between turns', state: 'idle', by: 'session.command', go: () => press(strings.compose.send) },
    { sent: 'into the queue', state: 'running', by: 'session.send', go: () => press(strings.compose.send) },
    { sent: 'to stop the turn', state: 'needs_approval', by: 'session.send', go: interrupt },
  ] as const)('over a command sent $sent is told in the device’s words', async ({ state, by, go }) => {
    refuses('conflict', WHY, by);
    open({ agent: claudeAgent, state, control: 'shared' });
    write('/compact');
    await go();
    expect(asked(by)).toHaveLength(1);
    expect(await screen.findByRole('alert')).toHaveTextContent(WHY);
    expect(field()).toHaveValue('/compact');
  });

  it.each([
    { what: 'a command', text: '/compact', whose: 'device', says: WHY },
    { what: 'a message', text: 'And the tests', whose: 'app', says: strings.errors.conflictTerminal },
  ])('over $what that is sent again is told in the $whose’s words', async ({ text, says }) => {
    refuses('timeout');
    open({ agent: claudeAgent, control: 'shared' });
    write(text);
    await press(strings.compose.send);
    refuses('conflict', WHY);
    await user.click(await screen.findByRole('button', { name: strings.common.retry }));
    expect(await screen.findByText(says)).toBeInTheDocument();
  });

  it.each([
    { what: 'made a command', entry: QUEUE[1]!, to: '/compact', go: strings.compose.send, whose: 'device', says: WHY },
    { what: 'put back as the command it was', entry: QUEUE[0]!, go: strings.common.cancel, whose: 'device', says: WHY },
    {
      what: 'put back as the message it was',
      entry: QUEUE[1]!,
      go: strings.common.cancel,
      whose: 'app',
      says: strings.errors.conflictTerminal,
    },
  ])('over an entry of the queue $what is told in the $whose’s words', async ({ entry, to = entry.text, go, says }) => {
    refuses('conflict', WHY);
    open();
    await edit(entry.text);
    write(to);
    await press(go);
    expect(await screen.findByRole('alert')).toHaveTextContent(says);
    expect(strip()).toBeInTheDocument();
  });

  it('over a line that brings files is told in the app’s words, as it is a message', () => {
    const conflict = new RequestError({ code: 'conflict', message: WHY });
    const says = (...files: string[]) =>
      lineRefusal(conflict, { text: '/compact', attachments: files.map(file) }, commandsFor('codex'));
    expect(says()).toBe(WHY);
    expect(says('trace.log')).toBe(strings.errors.conflictTerminal);
  });
});

describe('an entry of the queue', () => {
  it.each([
    { from: '/Review the auth change', ts: 1_000, to: '/Review the auth change, and the tests' },
    { from: '/Review the auth change', ts: 1_000, to: 'Look at the auth change' },
    { from: '/Review the auth change', ts: 1_000, to: '/status' },
    { from: 'Then run the full test suite.', ts: 2_000, to: '/compact' },
    { from: 'Then run the full test suite.', ts: 2_000, to: '/model' },
  ])('goes back into its place as $to', async ({ from, ts, to }) => {
    open();
    await edit(from);
    expect(field()).toHaveValue(from);
    write(to);
    await press(strings.compose.send);
    expect(asked('session.send')).toEqual([line(to, { mode: 'queue', queue_ts: ts })]);
    expect(asked('session.command')).toEqual([]);
    await waitFor(() => expect(strip()).toBeNull());
  });

  it('goes back by the same request once the turn has ended', async () => {
    open({ state: 'idle' });
    await edit(QUEUE[0]!.text);
    await press(strings.compose.send);
    expect(asked('session.send')).toEqual([line(QUEUE[0]!.text, { mode: 'queue', queue_ts: 1_000 })]);
    expect(asked('session.command')).toEqual([]);
  });

  it('stops the turn and runs from the menu, which keeps no place in the queue', async () => {
    open();
    await edit(QUEUE[0]!.text);
    await press(strings.compose.more);
    await press(strings.compose.now);
    expect(asked('session.send')).toEqual([line(QUEUE[0]!.text, { mode: 'interrupt' })]);
    await waitFor(() => expect(strip()).toBeNull());
  });

  it.each(ANSWERED)('leaves the field with the answer, and nothing behind, where it $does, answered behind $at', async (way) => {
    hold([], { queue: [QUEUE[1]!] });
    const device = answersLater();
    open();
    await edit(QUEUE[1]!.text);
    happens({ kind: 'queue', pending: [] });
    write('/compact');
    for (const name of way.names) await press(name);
    way.first.forEach(happens);
    expect(places()).toBe('1 in the conversation, 0 in Up next, and in the field');
    expect(await goesByTheQueue(idOf(0), way, device.give)).toEqual(
      inTurn(way).map((place, i) => (i < way.at ? `${place}, and in the field` : place)),
    );
    expect(strip()).toBeNull();
    expect(field()).toHaveValue('');
    ranOnce('/compact');
  });

  it('stays in the field with the device’s reason when it is refused', async () => {
    refuses('bad_request', '/compact takes no argument');
    open();
    await edit(QUEUE[1]!.text);
    attach('trace.log');
    write('/compact now');
    await press(strings.compose.send);
    expect(await screen.findByRole('alert')).toHaveTextContent('/compact takes no argument');
    expect(field()).toHaveValue('/compact now');
    expect(strip()).toBeInTheDocument();
    expect(attached()).toEqual(['trace.log']);
  });

  it('that has become a command leaves the files in the field, beside what was there before', async () => {
    open();
    attach('notes.txt');
    write('half a thought');
    await edit(QUEUE[1]!.text);
    attach('trace.log');
    write('/compact');
    await press(strings.compose.send);
    await waitFor(() => expect(field()).toHaveValue('half a thought'));
    expect(asked('session.send')).toEqual([line('/compact', { mode: 'queue', queue_ts: 2_000 })]);
    expect(attached()).toEqual(['trace.log', 'notes.txt']);
  });

  it('says that there was no room for some of them, to whoever has left the page as well', async () => {
    const device = answersLater();
    const page = open();
    const old = Array.from({ length: MAX_CARRIED - 1 }, (_, i) => `old-${i}.txt`);
    attach(...old);
    await edit(QUEUE[1]!.text);
    attach('trace.log', 'more.log');
    write('/compact');
    await press(strings.compose.send);
    page.unmount();
    await device.give();
    open();
    expect(screen.getByRole('alert')).toHaveTextContent(strings.compose.attachTooMany(MAX_CARRIED));
    expect(attached()).toEqual(['trace.log', ...old]);
  });

  it('drops them on Cancel, which puts back what was queued', async () => {
    open();
    await edit(QUEUE[0]!.text);
    attach('trace.log');
    await press(strings.common.cancel);
    await waitFor(() => expect(strip()).toBeNull());
    expect(asked('session.send')).toEqual([line(QUEUE[0]!.text, { mode: 'queue', queue_ts: 1_000 })]);
    expect(attached()).toEqual([]);
  });

  it('leaves out what was taken out while it was on its way back', async () => {
    const device = answersLater();
    open();
    await edit(QUEUE[1]!.text);
    attach('secret.txt', 'trace.log');
    write('/compact');
    await press(strings.compose.send);
    await press(strings.a11y.choice(strings.common.remove, 'secret.txt'));
    await device.give();
    expect(strip()).toBeNull();
    expect(attached()).toEqual(['trace.log']);
  });

  it.each([
    { how: 'taken', by: 'session.send', opened: {} },
    { how: 'refused', by: 'session.send', opened: {} },
    { how: 'refused', by: 'session.command', opened: { agent: older, state: 'idle' } },
  ] as const)('is nothing to who has signed in before $by is $how', async ({ how, by, opened }) => {
    const device = answersLater(by);
    open(opened);
    await edit(QUEUE[1]!.text);
    attach('trace.log');
    write('/compact');
    await press(strings.compose.send);
    expect(asked(by)).toHaveLength(1);
    act(signOut);
    // They have an entry of the same conversation in the field.
    act(() => useDrafts.getState().beginEdit(KEY, { ts: 3_000, text: 'theirs' }));
    const { drafts } = useDrafts.getState();
    await (how === 'taken' ? device.give() : device.refuse('bad_request', 'no'));
    expect(useDrafts.getState().drafts).toEqual(drafts);
  });
});

describe('an entry of the queue of a device that cannot hold a command', () => {
  it('stays in the field as one while a turn runs', async () => {
    open({ agent: older });
    await edit(QUEUE[1]!.text);
    write('/compact');
    await press(strings.compose.send);
    expect(screen.getByRole('alert')).toHaveTextContent(strings.commands.whileRunning);
    expect(field()).toHaveValue('/compact');
    expect(strip()).toBeInTheDocument();
    expect(asked('session.send')).toEqual([]);
    expect(asked('session.command')).toEqual([]);
  });

  it('runs as one between turns, and ends the edit', async () => {
    open({ agent: older, state: 'idle' });
    await edit(QUEUE[1]!.text);
    write('/compact');
    await press(strings.compose.send);
    expect(asked('session.command')).toEqual([{ session_id: session.session_id, name: 'compact' }]);
    expect(asked('session.send')).toEqual([]);
    await waitFor(() => expect(strip()).toBeNull());
    expect(field()).toHaveValue('');
  });
});
