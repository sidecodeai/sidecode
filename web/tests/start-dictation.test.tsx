/**
 * The microphone of the new-session page (`StartBox.tsx`). It is the conversation's
 * own, tested with the composer (`batch-dictation.test.tsx`, the `voice-*` files);
 * what is here is what the page makes of it: nothing is recorded or dialled before
 * the permission, the words start nothing by themselves, a start waits for all of
 * them until Cancel gives them up or they fail to come, what was chosen for them
 * waits with it, and leaving the page or signing out closes the microphone. The real
 * controller and job store run, over a fake gateway and a silent microphone.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { App } from '../src/App';
import { forgetConsents } from '../src/stores/aiConsent';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { useDictationJobs } from '../src/stores/dictationJobs';
import { draftOf, useDrafts } from '../src/stores/drafts';
import { useSettings } from '../src/stores/settings';
import { NEW_SESSION } from '../src/stores/start';
import { strings } from '../src/strings';
import { json } from './json';
import { pressClock } from './pressClock';
import { stubSpeech, unstubSpeech, type Speech, type SpeechSocket } from './speechGateway';
import {
  address,
  answering,
  begin,
  field,
  folder,
  freshTab,
  madeOf,
  openStart,
  settled,
} from './startPage';
import { agreedToVoice, VOICE_ACCOUNT } from './voiceConsent';

const link = vi.hoisted(() => ({ rpc: vi.fn(), socket: null as unknown }));

vi.mock('../src/lib/gateway', () => ({
  rpc: link.rpc,
  getSocket: () => link.socket,
  setSocket: (socket: unknown) => {
    link.socket = socket;
  },
}));

let speech: Speech;
let user: ReturnType<typeof userEvent.setup>;
/** Words that have just come are not for a press at once, so whoever looks at them first moves it on. */
let clock: ReturnType<typeof pressClock>;

beforeEach(() => {
  agreedToVoice();
  speech = stubSpeech();
  user = userEvent.setup();
  clock = pressClock();
  link.rpc.mockReset();
  link.rpc.mockImplementation(answering());
  freshTab();
  useDictationJobs.getState().reset();
  useSettings.setState({ language: 'en', polishEnabled: false });
  transcribes(true);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  unstubSpeech();
  link.socket = null;
  useConnection.setState({ stt: { enabled: false }, polish: { enabled: false } });
  useSettings.setState({ polishEnabled: false });
  useAuth.setState({ status: 'unknown', username: null });
});

/** The gateway's hello: it transcribes, as the audio arrives or only afterwards (A57). */
const transcribes = (streaming: boolean) =>
  useConnection.setState({ stt: { enabled: true, streaming } });

const asked = (type: string) =>
  link.rpc.mock.calls
    .filter(([name]) => name === type)
    .map(([, params]) => params as Record<string, unknown>);
const mic = () => screen.getByRole('button', { name: strings.compose.dictate });
const done = () => screen.getByRole('button', { name: strings.voice.done });
const cancel = () =>
  screen.getByRole('button', { name: strings.a11y.choice(strings.common.cancel, strings.compose.dictate) });
/** The round button as a spinner, while the words are on their way. */
const waiting = () => screen.queryByRole('button', { name: strings.voice.finishing });
const written = () => draftOf(NEW_SESSION)(useDrafts.getState()).text;

/** Longer than a plain Enter waits before it counts (`useImeGuard.ts`). */
const aMoment = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 100)));

/** Presses the microphone, and returns its socket once it listens. */
async function listening(): Promise<SpeechSocket> {
  await user.click(mic());
  await waitFor(() => expect(done()).toBeEnabled());
  return speech.dialled.find(({ url }) => new URL(url).pathname === '/ws/stt')!;
}

/** Tells the dictation it is over, and waits until the gateway has heard so. */
async function finished(socket: SpeechSocket): Promise<void> {
  await user.click(done());
  await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
}

const partial = (socket: SpeechSocket, text: string) =>
  act(() => socket.deliver({ type: 'stt.partial', text }));
const final = (socket: SpeechSocket, text: string) =>
  act(() => socket.deliver({ type: 'stt.final', text }));

/** A start that stays out until it is told to have made its session. */
function heldStart(): { answer: () => void } {
  let resolve: (value: unknown) => void = () => undefined;
  link.rpc.mockImplementation(
    answering({ 'session.create': () => new Promise((done) => (resolve = done)) }),
  );
  return { answer: () => resolve({ session: madeOf(asked('session.create')[0]!) }) };
}

describe('the microphone', () => {
  it('stands between the settings and the button, where the gateway transcribes', async () => {
    useConnection.setState({ stt: { enabled: false } });
    openStart();
    await settled();
    expect(screen.queryByRole('button', { name: strings.compose.dictate })).toBeNull();

    act(() => transcribes(true));
    const row = [...document.querySelectorAll('.composer-box button')];
    expect(row.slice(-2)).toEqual([mic(), begin()]);
    expect(document.querySelector('.composer-box-options')).not.toContainElement(mic());
  });

  it('asks for the permission first, and is neither opened nor heard before it is given', async () => {
    forgetConsents(VOICE_ACCOUNT);
    openStart();
    await settled();
    await user.type(field(), 'after lunch');

    await user.click(mic());
    const page = screen.getByRole('dialog', { name: strings.consent.dictation.title });
    expect(within(page).getByText(strings.consent.dictation.lead)).toBeInTheDocument();
    await user.click(within(page).getByRole('button', { name: strings.consent.notNow }));
    await user.click(mic());
    expect(speech).toEqual({ dialled: [], microphone: { asked: 0, open: 0 } });
    expect(field()).toHaveValue('after lunch');

    await user.click(screen.getByRole('button', { name: strings.consent.agree }));
    await waitFor(() => expect(done()).toBeEnabled());
    expect(speech.microphone).toEqual({ asked: 1, open: 1 });
    expect(speech.dialled).toHaveLength(1);
  });

  it('cannot be pressed while a start is out', async () => {
    const start = heldStart();
    openStart();
    await settled();
    await user.type(field(), 'fix the build{Enter}');
    await waitFor(() => expect(asked('session.create')).toHaveLength(1));

    expect(mic()).toBeDisabled();
    start.answer();
    await waitFor(() => expect(address()).toBe('/sessions/dev-mac/ses-new'));
    expect(speech.microphone.asked).toBe(0);
  });
});

describe('a dictation', () => {
  it('writes into the field, and starts nothing until the person does', async () => {
    openStart();
    await settled();
    const socket = await listening();
    expect(screen.getByText(strings.voice.transcribing)).toBeInTheDocument();
    expect(document.querySelector('.composer-box-options .voice-meter')).not.toBeNull();

    partial(socket, 'fix the');
    expect(field()).toHaveValue('fix the');
    await finished(socket);
    expect(waiting()).not.toBeNull();
    final(socket, 'fix the build');
    expect(field()).toHaveValue('fix the build');
    expect(speech.microphone.open).toBe(0);
    await aMoment();
    expect(asked('session.create')).toHaveLength(0);

    clock.later();
    await user.click(begin());
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.send')[0]).toMatchObject({ session_id: 'ses-new', text: 'fix the build' });
  });

  it('keeps Enter from starting while it listens, and while its words are awaited', async () => {
    openStart();
    await settled();
    const socket = await listening();
    partial(socket, 'fix the');
    act(() => field().focus());
    await user.keyboard('{Enter}{Meta>}{Enter}{/Meta}');
    await aMoment();
    expect(asked('session.create')).toHaveLength(0);
    expect(done()).toBeEnabled();

    await finished(socket);
    act(() => field().focus());
    await user.keyboard('{Enter}');
    await aMoment();
    expect(asked('session.create')).toHaveLength(0);

    final(socket, 'fix the build');
    clock.later();
    await user.keyboard('{Enter}');
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.send')[0]).toMatchObject({ text: 'fix the build' });
  });

  it('keeps the shortcut from starting on any other control as well', async () => {
    openStart();
    await settled();
    // The microphone was pressed, so the keys are its own and not the field's.
    const socket = await listening();
    partial(socket, 'fix the');
    for (const control of [cancel(), done()]) {
      act(() => control.focus());
      await user.keyboard('{Meta>}{Enter}{/Meta}');
    }
    await aMoment();
    expect(asked('session.create')).toHaveLength(0);
    expect(done()).toBeEnabled();

    await finished(socket);
    act(() => screen.getByRole('radio', { name: 'Codex' }).focus());
    await user.keyboard('{Control>}{Enter}{/Control}');
    await aMoment();
    expect(asked('session.create')).toHaveLength(0);

    final(socket, 'fix the build');
    clock.later();
    await user.keyboard('{Control>}{Enter}{/Control}');
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.send')[0]).toMatchObject({ text: 'fix the build' });
  });

  it('leaves what was typed before it on Cancel', async () => {
    openStart();
    await settled();
    await user.type(field(), 'after lunch');
    const socket = await listening();
    partial(socket, 'fix the');
    expect(field()).toHaveValue('after lunch fix the');

    clock.later();
    await user.click(cancel());
    expect(field()).toHaveValue('after lunch');
    expect(socket.said('stt.cancel')).toBe(true);
    expect(speech.microphone.open).toBe(0);
    expect(begin()).toBeEnabled();
  });

  it('closes a microphone handed over after Cancel, and can be started again at once', async () => {
    const open = navigator.mediaDevices.getUserMedia;
    const answers: (() => void)[] = [];
    vi.spyOn(navigator.mediaDevices, 'getUserMedia').mockImplementation(
      () => new Promise((resolve) => answers.push(() => resolve(open()))),
    );
    const clock = pressClock();
    openStart();
    await settled();
    await user.click(mic());
    clock.later();
    await user.click(cancel());
    clock.later();
    await user.click(mic());
    expect(answers).toHaveLength(2);

    await act(async () => answers[0]!());
    expect(speech.microphone).toEqual({ asked: 1, open: 0 });
    expect(speech.dialled).toEqual([]);

    await act(async () => answers[1]!());
    await waitFor(() => expect(done()).toBeEnabled());
    expect(speech.microphone).toEqual({ asked: 2, open: 1 });
    expect(speech.dialled).toHaveLength(1);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('is waited for even when it is typed over, because its draft goes with the start', async () => {
    transcribes(false);
    openStart();
    await settled();
    const socket = await listening();
    expect(document.querySelector('.composer-box')).toHaveClass('sound-alone');
    expect(field().getAttribute('placeholder')).toBe('');

    // Reaching for the field is Done, and typing waits for nothing.
    await user.click(field());
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    await user.keyboard('in the gateway{Enter}');
    await aMoment();
    expect(field()).toHaveValue('in the gateway');
    expect(waiting()).not.toBeNull();
    expect(asked('session.create')).toHaveLength(0);

    final(socket, 'fix the build');
    expect(field()).toHaveValue('in the gateway fix the build');
    clock.later();
    await user.click(begin());
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.send')[0]).toMatchObject({ text: 'in the gateway fix the build' });
  });

  it('is given up on Cancel, also while its words are awaited, and the button is back', async () => {
    transcribes(false);
    openStart();
    await settled();
    const socket = await listening();
    await user.click(field());
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    await user.keyboard('in the gateway');
    expect(waiting()).not.toBeNull();

    clock.later();
    await user.click(cancel());
    expect(waiting()).toBeNull();
    expect(screen.queryByText(strings.voice.finishing)).toBeNull();
    expect(mic()).toBeEnabled();
    expect(socket.said('stt.cancel')).toBe(true);

    // What the gateway makes of the recording all the same belongs nowhere.
    final(socket, 'fix the build');
    expect(field()).toHaveValue('in the gateway');
    await user.click(begin());
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.send')[0]).toMatchObject({ text: 'in the gateway' });
  });

  it.each([
    ['after Done', 'are refused'],
    ['after Done', 'never come'],
    ['under what is typed', 'are refused'],
    ['under what is typed', 'never come'],
  ])('gives the button back when the words awaited %s %s (A57)', async (awaited, end) => {
    transcribes(false);
    openStart();
    await settled();
    await user.type(field(), 'after lunch');
    const socket = await listening();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

    if (awaited === 'after Done') fireEvent.click(done());
    else {
      fireEvent.pointerDown(field());
      fireEvent.change(field(), { target: { value: 'after lunch, typed' } });
    }
    await pass(0);
    expect(socket.said('stt.stop')).toBe(true);
    expect(waiting()).not.toBeNull();

    if (end === 'are refused') {
      act(() => socket.deliver({ type: 'stt.error', code: 'upstream', message: 'upstream' }));
    } else {
      await pass(30_000);
    }
    expect(screen.getByRole('alert')).toHaveTextContent(strings.voice.failed);
    expect(waiting()).toBeNull();
    expect(mic()).toBeEnabled();
    vi.useRealTimers();

    const words = awaited === 'after Done' ? 'after lunch' : 'after lunch, typed';
    expect(field()).toHaveValue(words);
    clock.later();
    await user.click(begin());
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.send')[0]).toMatchObject({ text: words });
  });

  it('is polished before it can go, and takes the way back with it when it does (A29)', async () => {
    let answer: (response: Response) => void = () => undefined;
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((resolve) => (answer = resolve))));
    useConnection.setState({ polish: { enabled: true } });
    useSettings.setState({ polishEnabled: true, polishModel: 'gpt-4.1-mini' });
    heldStart();
    openStart();
    await settled();
    const socket = await listening();
    await finished(socket);
    final(socket, 'um fix the the build');
    expect(screen.getByRole('button', { name: strings.voice.polishing })).toHaveAttribute('aria-busy');

    await act(async () => answer(json({ text: 'Fix the build.' })));
    await waitFor(() => expect(field()).toHaveValue('Fix the build.'));
    expect(screen.getByRole('button', { name: strings.voice.undo })).toBeInTheDocument();

    clock.later();
    await user.click(begin());
    await waitFor(() => expect(asked('session.create')).toHaveLength(1));
    expect(screen.queryByRole('button', { name: strings.voice.undo })).toBeNull();
    expect(field()).toHaveValue('Fix the build.');
  });
});

/** As in a conversation (`composer-done-twice.test.tsx`): the words are a draft until they have been looked at. */
describe('a second press right after Done', () => {
  const inField = (keys: string) => async () => {
    act(() => field().focus());
    await user.keyboard(keys);
  };

  it.each([
    ['the button', () => user.click(begin())],
    ['Enter', inField('{Enter}')],
    ['the shortcut', inField('{Meta>}{Enter}{/Meta}')],
  ])('starts nothing by %s, which starts it after a look', async (_by, press) => {
    openStart();
    await settled();
    const socket = await listening();
    await finished(socket);
    final(socket, 'fix the build');
    await press();
    await aMoment();
    expect(asked('session.create')).toHaveLength(0);
    expect(field()).toHaveValue('fix the build');

    clock.later();
    await press();
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.create')).toHaveLength(1);
    expect(asked('session.send')[0]).toMatchObject({ text: 'fix the build' });
  });

  it('starts nothing with the words the model has just given back either', async () => {
    let answer: (response: Response) => void = () => undefined;
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((resolve) => (answer = resolve))));
    useConnection.setState({ polish: { enabled: true } });
    useSettings.setState({ polishEnabled: true, polishModel: 'gpt-4.1-mini' });
    openStart();
    await settled();
    const socket = await listening();
    await finished(socket);
    final(socket, 'um fix the the build');
    clock.later();
    await act(async () => answer(json({ text: 'Fix the build.' })));
    await waitFor(() => expect(field()).toHaveValue('Fix the build.'));

    await user.click(begin());
    await aMoment();
    expect(asked('session.create')).toHaveLength(0);
  });
});

describe('leaving the page', () => {
  it('closes the microphone, and the words are in the field on the way back', async () => {
    openStart();
    await settled();
    const socket = await listening();
    partial(socket, 'fix the');
    await user.click(screen.getByRole('button', { name: strings.nav.backToSessions }));
    expect(address()).toBe('/sessions');

    await waitFor(() => expect(speech.microphone.open).toBe(0));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    final(socket, 'fix the build');
    expect(written()).toBe('fix the build');

    await user.click(screen.getByRole('button', { name: 'Start another' }));
    await settled();
    expect(field()).toHaveValue('fix the build');
    expect(asked('session.create')).toHaveLength(0);
  });

  it('keeps the agent and the folder for words that are not in the field yet', async () => {
    transcribes(false);
    openStart();
    await settled();
    await user.click(screen.getByRole('radio', { name: 'pi' }));
    const used = screen.getByRole('group', { name: strings.start.recent });
    await user.click(within(used).getByRole('button', { name: /web/ }));
    const socket = await listening();
    await user.click(screen.getByRole('button', { name: strings.nav.backToSessions }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    expect(written()).toBe('');

    // Opened from the other computer, it is still the page that was left.
    await user.click(screen.getByRole('button', { name: 'Start another' }));
    await settled();
    expect(waiting()).not.toBeNull();
    expect(screen.getByRole('radio', { name: 'pi' })).toBeChecked();
    expect(folder()).toHaveTextContent('~/dev/web');

    final(socket, 'fix the build');
    clock.later();
    await user.click(begin());
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.create')[0]).toMatchObject({
      device_id: 'dev-mac',
      agent: 'pi',
      cwd: '/Users/me/dev/web',
    });
    expect(asked('session.send')[0]).toMatchObject({ text: 'fix the build' });
  });
});

describe('signing out', () => {
  /** The whole app on this page, signed in over a socket of its own. */
  async function openApp(): Promise<void> {
    useConnection.setState({ status: 'idle' });
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const { pathname } = new URL(String(input), 'http://gateway.test');
        if (pathname !== '/api/session') return json({});
        return json({ ok: true, user: { username: VOICE_ACCOUNT, role: 'member' }, exp: 0 });
      }),
    );
    render(
      <MemoryRouter initialEntries={['/sessions/new?device=dev-mac']}>
        <App />
      </MemoryRouter>,
    );
    await settled();
    act(() => transcribes(true));
  }

  it.each([
    ['the person signs out', () => useAuth.getState().logout()],
    [
      'the gateway ends the session',
      async () => speech.dialled.find(({ url }) => url.endsWith('/ws/app'))!.onclose?.({ code: 4401 }),
    ],
  ])('closes the microphone when %s, and leaves nobody the words', async (_when, leave) => {
    await openApp();
    const socket = await listening();
    partial(socket, 'fix the');
    expect(speech.microphone.open).toBe(1);

    await act(async () => leave());
    expect(await screen.findByText(strings.login.subtitle)).toBeInTheDocument();
    await waitFor(() => expect(speech.microphone.open).toBe(0));
    expect(socket.said('stt.cancel')).toBe(true);
    final(socket, 'fix the build');
    expect(useDrafts.getState().drafts).toEqual({});
    expect(useDictationJobs.getState().jobs).toEqual({});
  });
});
