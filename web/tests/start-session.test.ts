/**
 * Starting a session with its first message (`features/sessions/start`): the
 * session is asked for once, the words go only into a session the computer said
 * it started, and whatever fails, they are still there with the reason.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { canCarry, startSession } from '../src/features/sessions/start/startSession';
import { api } from '../src/lib/api';
import { RequestError } from '../src/lib/ws';
import type { CreateSessionParams } from '../src/protocol/frames';
import type { Session } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { draftOf, useDrafts, type Draft } from '../src/stores/drafts';
import { useOutbox } from '../src/stores/outbox';
import { keyOf, useSessions } from '../src/stores/sessions';
import { signOut } from '../src/stores/signOut';
import { NEW_SESSION, useStart } from '../src/stores/start';
import { strings } from '../src/strings';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const PARAMS: CreateSessionParams = { device_id: 'dev-mac', agent: 'codex', cwd: '/Users/me/dev/web' };

const session = (id: string, over: Partial<Session> = {}): Session => ({
  session_id: id,
  device_id: 'dev-mac',
  agent: 'codex',
  title: '',
  cwd: '/Users/me/dev/web',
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
  ...over,
});

const MADE = session('ses-new');
const file = (name: string) => ({ name, mime: 'text/plain', data_base64: 'aGk=', size: 2 });

const onPage = (): Draft => draftOf(NEW_SESSION)(useDrafts.getState());
const inSession = (made: Session): Draft => draftOf(keyOf(made))(useDrafts.getState());
const asked = (type: string) => rpcMock.mock.calls.filter(([name]) => name === type);

/** What the gateway answers to each request; one it is given no answer for never comes back. */
function gateway(answers: Record<string, () => Promise<unknown>>): void {
  rpcMock.mockImplementation((type: string) => answers[type]?.() ?? new Promise(() => undefined));
}

const refuses = (code: string, message = '') => () => Promise.reject(new RequestError({ code, message }));

/** The page the person is looking at; the function returned is where it was told to go. */
function openPage(): () => string[] {
  const went: string[] = [];
  useStart.getState().openPage((key) => {
    went.push(key);
    return Promise.resolve();
  });
  return () => went;
}

function write(text: string, ...files: ReturnType<typeof file>[]): void {
  useDrafts.getState().setText(NEW_SESSION, text);
  useDrafts.getState().addAttachments(NEW_SESSION, files);
}

beforeEach(() => {
  rpcMock.mockReset();
  useSessions.setState({ sessions: {}, loaded: true });
  useChat.getState().reset();
  useOutbox.getState().reset();
  useStart.getState().reset();
  useStart.setState({ leave: null });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('another session where one is (A82)', () => {
  const { device_id: deviceId, agent, cwd: folder } = MADE;

  it('is chosen on its computer, in its folder and with its agent, and nothing else is', () => {
    const { pickDevice, setOptions, setWorktree, chooseLike } = useStart.getState();
    pickDevice('dev-ci');
    setOptions('pi', { model: 'pi-large' });
    setWorktree(true);
    chooseLike(MADE);
    expect(useStart.getState().choices).toEqual({
      deviceId,
      agent,
      folder,
      options: {},
      typed: false,
      worktree: false,
    });
  });

  it('leaves alone what a start that is out was given', () => {
    useStart.getState().typeFolder('/srv/api');
    useStart.getState().begin();
    useStart.getState().chooseLike(MADE);
    expect(useStart.getState().choices).toMatchObject({ deviceId: null, folder: '/srv/api' });
  });
});

describe('a start the computer answers', () => {
  it('sends the words and the files into the new session, and leaves the page empty', async () => {
    gateway({
      'session.create': () => Promise.resolve({ session: MADE }),
      'session.send': () => Promise.resolve({ accepted: 'sent' }),
    });
    const went = openPage();
    useStart.getState().pickAgent('codex');
    write('  fix the build \n', file('log.txt'));

    await startSession(PARAMS);

    expect(asked('session.create')).toEqual([['session.create', PARAMS]]);
    expect(asked('session.send')).toEqual([
      [
        'session.send',
        {
          session_id: 'ses-new',
          text: 'fix the build',
          mode: 'auto',
          attachments: [{ name: 'log.txt', mime: 'text/plain', data_base64: 'aGk=' }],
        },
        expect.anything(),
      ],
    ]);
    // The conversation shows the words before the computer has echoed them.
    expect(useChat.getState().sessions['dev-mac/ses-new']?.timeline.optimistic).toHaveLength(1);
    expect(went()).toEqual(['dev-mac/ses-new']);
    expect(onPage()).toMatchObject({ text: '', attachments: [], refused: [] });
    expect(useStart.getState()).toMatchObject({ run: null, choices: { agent: null } });
  });

  it('only opens the session when nothing was written', async () => {
    gateway({ 'session.create': () => Promise.resolve({ session: MADE }) });
    const went = openPage();
    write('   ');

    await startSession(PARAMS);

    expect(asked('session.send')).toHaveLength(0);
    expect(went()).toEqual(['dev-mac/ses-new']);
    expect(onPage().text).toBe('');
  });

  // The button waits for the files, so this is not a way to lose one; it is what the next start must not find.
  it('leaves nothing for the next one of a file that is read only when it is over', async () => {
    gateway({
      'session.create': () => Promise.resolve({ session: MADE }),
      'session.send': () => Promise.resolve({ accepted: 'sent' }),
    });
    const late = { name: 'late.png', mime: 'image/png', size: 2, data_base64: null };
    useDrafts.getState().addAttachments(NEW_SESSION, [late]);
    write('look at this');
    await startSession(PARAMS);
    useDrafts.getState().fileRead(NEW_SESSION, late, 'aGk=');
    useDrafts.getState().fileFailed(NEW_SESSION, late);

    expect(asked('session.send')[0]?.[1]).toMatchObject({ text: 'look at this' });
    expect(asked('session.send')[0]?.[1]).not.toHaveProperty('attachments');
    expect(useDrafts.getState().drafts).toEqual({});
  });

  it('asks once, however often it is pressed', async () => {
    let answer: (value: unknown) => void = () => undefined;
    gateway({
      'session.create': () => new Promise((resolve) => (answer = resolve)),
      'session.send': () => Promise.resolve({ accepted: 'sent' }),
    });
    write('once');
    const first = startSession(PARAMS);
    await startSession(PARAMS);
    await startSession(PARAMS);
    answer({ session: MADE });
    await first;

    expect(asked('session.create')).toHaveLength(1);
    expect(asked('session.send')).toHaveLength(1);
  });

  it('keeps the page as it is until the page has gone', async () => {
    gateway({
      'session.create': () => Promise.resolve({ session: MADE }),
      'session.send': () => Promise.resolve({ accepted: 'sent' }),
    });
    let gone: () => void = () => undefined;
    const left = vi.fn(() => new Promise<void>((resolve) => (gone = resolve)));
    useStart.getState().openPage(left);
    write('stay');
    const done = startSession(PARAMS);
    await vi.waitFor(() => expect(left).toHaveBeenCalled());

    expect(onPage().text).toBe('stay');
    expect(useStart.getState().run).not.toBeNull();
    gone();
    await done;
    expect(onPage().text).toBe('');
    expect(useStart.getState().run).toBeNull();
  });

  it('sends the words though the person has gone elsewhere, and moves nobody', async () => {
    gateway({
      'session.create': () => Promise.resolve({ session: MADE }),
      'session.send': () => Promise.resolve({ accepted: 'sent' }),
    });
    const close = useStart.getState().openPage(() => Promise.reject(new Error('not there')));
    write('go on without me');
    const done = startSession(PARAMS);
    close();
    await done;

    expect(asked('session.send')).toHaveLength(1);
    expect(onPage().text).toBe('');
  });

  it('gives refused words back as a draft of the session, with the reason', async () => {
    gateway({
      'session.create': () => Promise.resolve({ session: MADE }),
      'session.send': refuses('device_offline'),
    });
    const went = openPage();
    write('hello', file('a.txt'));

    await startSession(PARAMS);

    await vi.waitFor(() =>
      expect(inSession(MADE)).toMatchObject({
        text: 'hello',
        attachments: [{ name: 'a.txt' }],
        refused: [strings.errors.deviceOffline],
      }),
    );
    expect(went()).toEqual(['dev-mac/ses-new']);
    expect(useChat.getState().sessions['dev-mac/ses-new']?.timeline.optimistic).toHaveLength(0);
    expect(asked('session.send')).toHaveLength(1);
  });

  it('leaves an uncertain delivery to the conversation, which offers Retry', async () => {
    gateway({
      'session.create': () => Promise.resolve({ session: MADE }),
      'session.send': refuses('timeout'),
    });
    openPage();
    write('hello');

    await startSession(PARAMS);

    await vi.waitFor(() =>
      expect(useOutbox.getState().forSession('dev-mac/ses-new')).toMatchObject([
        { text: 'hello', error: '' },
      ]),
    );
    expect(asked('session.send')).toHaveLength(1);
    expect(inSession(MADE).text).toBe('');
  });
});

describe('a start that is refused', () => {
  it("keeps everything on the page and says why in the computer's own words", async () => {
    gateway({ 'session.create': refuses('agent_unavailable', 'could not start codex: not signed in') });
    const went = openPage();
    useStart.getState().typeFolder('/srv/app');
    write('hello', file('a.txt'));

    await startSession(PARAMS);

    expect(onPage()).toMatchObject({
      text: 'hello',
      attachments: [{ name: 'a.txt' }],
      refused: ['could not start codex: not signed in'],
    });
    expect(useStart.getState()).toMatchObject({ run: null, choices: { folder: '/srv/app' } });
    expect(went()).toEqual([]);
    expect(asked('session.send')).toHaveLength(0);
  });

  it.each([
    ['device_offline', 'dev-mac is offline', strings.errors.deviceOffline],
    ['disconnected', '', strings.errors.disconnected],
    ['bad_request', '', strings.start.failed],
  ])("says %s in the app's words", async (code, message, sentence) => {
    gateway({ 'session.create': refuses(code, message) });
    await startSession(PARAMS);
    expect(onPage().refused).toEqual([sentence]);
  });

  it('can be tried again, and drops the old reason', async () => {
    gateway({ 'session.create': refuses('bad_request', 'no such folder') });
    write('hello');
    await startSession(PARAMS);
    let reasonThen: readonly string[] = ['unread'];
    gateway({
      'session.create': () => {
        reasonThen = onPage().refused;
        return Promise.resolve({ session: MADE });
      },
      'session.send': () => Promise.resolve({ accepted: 'sent' }),
    });
    await startSession(PARAMS);

    expect(reasonThen).toEqual([]);
    expect(asked('session.create')).toHaveLength(2);
    expect(asked('session.send')).toHaveLength(1);
  });

  it('refuses words past what one message carries, before anything is asked', () => {
    write('a'.repeat(64 * 1024 + 1));
    expect(canCarry()).toBe(false);
    expect(onPage().refused).toEqual([strings.composer.textTooLong]);
    expect(rpcMock).not.toHaveBeenCalled();

    useDrafts.getState().setText(NEW_SESSION, 'short');
    expect(canCarry()).toBe(true);
  });
});

describe('a start nobody answers', () => {
  const lists = (...answers: (Session[] | null)[]) => {
    const read = vi.spyOn(api, 'sessions');
    for (const sessions of answers) {
      if (sessions === null) read.mockRejectedValueOnce(new TypeError('Failed to fetch'));
      else read.mockResolvedValueOnce({ sessions });
    }
    return read;
  };

  it.each([
    ['the time ran out', 'timeout'],
    ['the connection went', 'internal'],
  ])('goes to the one session it can have started when %s, and sends nothing', async (_, code) => {
    const old = session('ses-old');
    useSessions.getState().replaceAll([old]);
    gateway({ 'session.create': refuses(code) });
    lists([old, MADE]);
    const went = openPage();
    write('hello', file('a.txt'));

    await startSession(PARAMS);

    expect(went()).toEqual(['dev-mac/ses-new']);
    expect(asked('session.create')).toHaveLength(1);
    expect(asked('session.send')).toHaveLength(0);
    expect(inSession(MADE)).toMatchObject({
      text: 'hello',
      attachments: [{ name: 'a.txt' }],
      refused: [strings.start.notSent],
    });
    expect(onPage().text).toBe('');
  });

  it('goes there without a word when there was nothing to send', async () => {
    gateway({ 'session.create': refuses('timeout') });
    lists([MADE]);
    const went = openPage();
    await startSession(PARAMS);
    expect(went()).toEqual(['dev-mac/ses-new']);
    expect(inSession(MADE).refused).toEqual([]);
  });

  it.each<[string, Session[]]>([
    ['nothing new is in the list', []],
    ['two sessions can be the one', [MADE, session('ses-other')]],
    ['the only new one is on another computer', [session('x', { device_id: 'dev-ci' })]],
    ["the only new one is another agent's", [session('x', { agent: 'claude' })]],
    ['the only new one is in another folder', [session('x', { cwd: '/Users/me/dev/webapp' })]],
    ['the only new one was started in a terminal', [session('x', { origin: 'terminal' })]],
    [
      'the only new one is in a worktree nobody asked for',
      [session('x', { cwd: '/Users/me/dev/web/.rc-worktrees/codex' })],
    ],
  ])('stays on the page, unsure, when %s', async (_, list) => {
    gateway({ 'session.create': refuses('timeout') });
    lists(list);
    const went = openPage();
    write('hello');

    await startSession(PARAMS);

    expect(went()).toEqual([]);
    expect(onPage()).toMatchObject({ text: 'hello', refused: [strings.start.unsure] });
    expect(useStart.getState().run).toBeNull();
    expect(asked('session.create')).toHaveLength(1);
    expect(asked('session.send')).toHaveLength(0);
  });

  it('cannot tell without a list from before the request', async () => {
    useSessions.setState({ sessions: {}, loaded: false });
    gateway({ 'session.create': refuses('timeout') });
    const read = lists([MADE]);
    openPage();
    write('hello');
    await startSession(PARAMS);
    expect(read).not.toHaveBeenCalled();
    expect(onPage().refused).toEqual([strings.start.unsure]);
  });

  it.each([
    ['the folder of the repository', '/Users/me/dev/web', '/Users/me/dev/web/.rc-worktrees/codex-2'],
    ['a folder inside it', '~/dev/web/src/', '/Users/me/dev/web/.rc-worktrees/codex'],
  ])('knows the worktree made for %s', async (_, cwd, made) => {
    const found = session('ses-tree', { cwd: made });
    gateway({ 'session.create': refuses('timeout') });
    lists([found]);
    const went = openPage();
    await startSession({ ...PARAMS, cwd, worktree: true });
    expect(went()).toEqual(['dev-mac/ses-tree']);
  });

  it('waits for the list to be readable, and for the session to have run', async () => {
    vi.useFakeTimers();
    gateway({ 'session.create': refuses('internal') });
    // Codex gives its session another id once it runs, so the first one is gone.
    const read = lists(null, [session('ses-early', { state: 'starting' })], [MADE]);
    const went = openPage();
    write('hello');

    const done = startSession(PARAMS);
    await vi.advanceTimersByTimeAsync(0);
    expect(read).toHaveBeenCalledTimes(1);
    expect(useStart.getState().run).not.toBeNull();
    await vi.advanceTimersByTimeAsync(4_000);
    await done;

    expect(read).toHaveBeenCalledTimes(3);
    expect(went()).toEqual(['dev-mac/ses-new']);
  });

  it('gives up on a list that never comes back', async () => {
    vi.useFakeTimers();
    gateway({ 'session.create': refuses('internal') });
    const read = vi.spyOn(api, 'sessions').mockRejectedValue(new TypeError('Failed to fetch'));
    openPage();
    write('hello');
    const done = startSession(PARAMS);
    await vi.advanceTimersByTimeAsync(60_000);
    await done;
    expect(read).toHaveBeenCalledTimes(8);
    expect(onPage().refused).toEqual([strings.start.unsure]);
    expect(useStart.getState().run).toBeNull();
  });

  it('moves no words behind the back of a person who has gone elsewhere', async () => {
    gateway({ 'session.create': refuses('timeout') });
    lists([MADE]);
    write('hello');
    await startSession(PARAMS);
    expect(onPage()).toMatchObject({ text: 'hello', refused: [strings.start.unsure] });
    expect(inSession(MADE).text).toBe('');
  });
});

describe('signing out during a start', () => {
  it('writes nothing of the account into the tab afterwards', async () => {
    let answer: (value: unknown) => void = () => undefined;
    gateway({ 'session.create': () => new Promise((resolve) => (answer = resolve)) });
    const went = openPage();
    write('private');
    const done = startSession(PARAMS);
    signOut();
    answer({ session: MADE });
    await done;

    expect(asked('session.send')).toHaveLength(0);
    expect(went()).toEqual([]);
    expect(useDrafts.getState().drafts).toEqual({});
    expect(useChat.getState().sessions).toEqual({});
  });

  it('leaves the next account free to start, and its start untouched by the answer to the last one', async () => {
    const answers: ((value: unknown) => void)[] = [];
    gateway({
      'session.create': () => new Promise((resolve) => answers.push(resolve)),
      'session.send': () => Promise.resolve({ accepted: 'sent' }),
    });
    openPage();
    write('private');
    const last = startSession(PARAMS);
    signOut();
    expect(useStart.getState().run).toBeNull();

    const went = openPage();
    write('of the next one');
    const next = startSession(PARAMS);
    expect(asked('session.create')).toHaveLength(2);
    const { run } = useStart.getState();
    answers[0]?.({ session: session('ses-last') });
    await last;
    expect(useStart.getState().run).toBe(run);
    expect(onPage().text).toBe('of the next one');
    expect(went()).toEqual([]);

    answers[1]?.({ session: MADE });
    await next;
    expect(went()).toEqual(['dev-mac/ses-new']);
    expect(asked('session.send').map(([, params]) => params)).toEqual([
      { session_id: 'ses-new', text: 'of the next one', mode: 'auto' },
    ]);
  });

  it('ends the search for a session nobody confirmed', async () => {
    let read: (value: { sessions: Session[] }) => void = () => undefined;
    vi.spyOn(api, 'sessions').mockReturnValue(new Promise((resolve) => (read = resolve)));
    gateway({ 'session.create': refuses('timeout') });
    openPage();
    write('private');
    const done = startSession(PARAMS);
    await vi.waitFor(() => expect(api.sessions).toHaveBeenCalled());
    signOut();
    read({ sessions: [MADE] });
    await done;

    expect(useSessions.getState().sessions).toEqual({});
    expect(useDrafts.getState().drafts).toEqual({});
  });

  it('forgets what was chosen', () => {
    useStart.getState().pickDevice('dev-mac');
    useStart.getState().typeFolder('/srv/secret');
    signOut();
    expect(useStart.getState().choices).toMatchObject({ deviceId: null, folder: null });
  });
});
