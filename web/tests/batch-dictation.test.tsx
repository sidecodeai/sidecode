/**
 * A57 — dictation through a gateway whose speech backend transcribes the
 * recording afterwards (`stt.streaming: false`). The composer asks for no
 * partials, says it is recording, leaves the field exactly as it was while the
 * person speaks, and lands the whole transcript in one step after Done. A hand
 * on the field hands the dictation to the job store, as leaving the session
 * does: typing gets Send back at once, and the words follow what was typed.
 * A gateway that streams, or is too old to say, dictates live as
 * before. The real dictation controller and job store run here, over a fake
 * gateway and a silent microphone.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { Composer } from '../src/features/chat/Composer';
import type { Session } from '../src/protocol/types';
import { useDictationJobs } from '../src/stores/dictationJobs';
import { useDrafts } from '../src/stores/drafts';
import { sessionKey } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { composerField } from './composerField';
import { stubSpeech, unstubSpeech, type Speech, type SpeechSocket } from './speechGateway';
import { agreedToVoice } from './voiceConsent';

const session: Session = {
  session_id: 'ses-1',
  device_id: 'dev-1',
  agent: 'claude',
  title: 'Fix flaky auth test',
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'idle',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'claude-sonnet-4-5',
  permission_mode: 'default',
  effort: 'high',
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};

let speech: Speech;

beforeEach(() => {
  agreedToVoice();
  speech = stubSpeech();
  // A test that ends while listening hands its dictation to the job store.
  useDictationJobs.getState().reset();
  useSettings.setState({ language: 'en', polishEnabled: false });
});

afterEach(unstubSpeech);

const KEY = sessionKey(session.device_id, session.session_id);

function setup(sttStreaming: boolean | undefined, polishEnabled = false) {
  const view = render(
    <Composer
      session={session}
      agent={claudeAgent}
      deviceOnline
      queue={[]}
      question={null}
      sttEnabled
      polishEnabled={polishEnabled}
      polishContext={() => []}
      {...(sttStreaming === undefined ? {} : { sttStreaming })}
      onSend={vi.fn().mockResolvedValue(undefined)}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />,
  );
  return {
    user: userEvent.setup(),
    field: composerField,
    unmount: view.unmount,
  };
}

const mic = () => screen.getByRole('button', { name: strings.compose.dictate });
const send = () => screen.queryByRole('button', { name: strings.compose.send });
/** The round button as a spinner while the words are on their way. */
const waiting = () => screen.queryByRole('button', { name: strings.voice.finishing });

/** The socket of the dictation under way, once it is listening. */
async function listening(user: ReturnType<typeof userEvent.setup>): Promise<SpeechSocket> {
  await user.click(mic());
  await waitFor(() => expect(screen.getByRole('button', { name: strings.voice.done })).toBeEnabled());
  return speech.dialled[0]!;
}

describe('a batch dictation in the composer', () => {
  it('asks for no partials and says it records, to be transcribed at Done', async () => {
    const { user } = setup(false);
    const socket = await listening(user);

    expect(new URL(socket.url).search).toBe('?partials=0');
    expect(screen.getByText(strings.voice.recording)).toBeInTheDocument();
    expect(screen.queryByText(strings.voice.transcribing)).toBeNull();
  });

  it('leaves the draft as it was while listening, then lands the transcript whole', async () => {
    const { user, field } = setup(false);
    await user.click(field());
    await user.keyboard('after lunch');
    const socket = await listening(user);

    // Nothing is pretended while the person speaks.
    act(() => socket.deliver({ type: 'stt.partial', text: 'not yet' }));
    expect(field()).toHaveValue('after lunch');

    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    expect(field()).toHaveValue('after lunch');
    expect(screen.getByText(strings.voice.finishing)).toBeInTheDocument();

    act(() => socket.deliver({ type: 'stt.final', text: 'run the auth suite' }));

    expect(field()).toHaveValue('after lunch run the auth suite');
    expect(screen.getByRole('button', { name: strings.compose.send })).toBeInTheDocument();
  });

  it('hands the dictation on when the field is reached for, and gives Send back to typing', async () => {
    const { user, field } = setup(false);
    const socket = await listening(user);

    // The tap is Done: the words are on their way, and the slot waits for them.
    await user.click(field());
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    expect(socket.said('stt.cancel')).toBe(false);
    expect(screen.queryByRole('button', { name: strings.voice.done })).toBeNull();
    expect(waiting()).not.toBeNull();
    expect(screen.getByText(strings.voice.finishing)).toBeInTheDocument();

    // Typing does not wait for them.
    await user.keyboard('typed first');
    expect(waiting()).toBeNull();
    expect(send()).toBeEnabled();
    expect(screen.getByText(strings.voice.finishing)).toBeInTheDocument();

    act(() => socket.deliver({ type: 'stt.final', text: 'then the dictation' }));

    expect(field()).toHaveValue('typed first then the dictation');
    expect(screen.queryByText(strings.voice.finishing)).toBeNull();
    expect(send()).toBeEnabled();
  });

  it('gives Send back to typing after Done too, and appends the words when they come', async () => {
    const { user, field } = setup(false);
    const socket = await listening(user);
    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    expect(waiting()).not.toBeNull();

    await user.click(field());
    await user.keyboard('while waiting');
    expect(waiting()).toBeNull();
    expect(send()).toBeEnabled();

    act(() => socket.deliver({ type: 'stt.final', text: 'the words' }));
    expect(field()).toHaveValue('while waiting the words');
  });

  it('offers no new dictation until the words on their way have landed', async () => {
    const { user } = setup(false);
    const socket = await listening(user);
    await user.click(composerField());
    await user.keyboard('typed');

    expect(mic()).toBeDisabled();
    act(() => socket.deliver({ type: 'stt.final', text: 'the words' }));
    expect(mic()).toBeEnabled();
  });

  it("says the gateway's error when Done is answered with one, keeping the draft", async () => {
    const { user, field } = setup(false);
    await user.click(field());
    await user.keyboard('as typed');
    const socket = await listening(user);
    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));

    // With no partials, a backend that fails is first heard at stt.stop.
    act(() => socket.deliver({ type: 'stt.error', code: 'internal', message: 'backend down' }));

    const notice = screen.getByRole('alert');
    expect(within(notice).getByText('backend down')).toBeInTheDocument();
    expect(field()).toHaveValue('as typed');
  });

  it('writes nothing when nothing was said', async () => {
    const { user, field } = setup(false);
    await user.click(field());
    await user.keyboard('as typed');
    const socket = await listening(user);

    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    act(() => socket.deliver({ type: 'stt.final', text: '' }));

    expect(field()).toHaveValue('as typed');
    expect(screen.getByRole('button', { name: strings.compose.send })).toBeInTheDocument();
  });
});

/**
 * A recording shows no words before its end, so while nothing is typed its waveform
 * has the field's room too: one row, on a phone as well, where the field otherwise
 * always has a row of its own.
 */
describe('the shape of a recording', () => {
  const box = () => document.querySelector<HTMLElement>('.composer-box')!;
  const hasOwnRow = () => box().hasAttribute('data-expanded');

  beforeEach(() => {
    vi.stubGlobal('matchMedia', () => ({
      matches: true,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  });

  it('is one row on a phone while nothing is typed, and two again once the words land', async () => {
    const { user, field } = setup(false);
    expect(hasOwnRow()).toBe(true);

    const socket = await listening(user);
    expect(hasOwnRow()).toBe(false);
    expect(box()).toHaveClass('sound-alone');
    // Nothing shows through the waveform that lies over the field.
    expect(field().placeholder).toBe('');

    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    act(() => socket.deliver({ type: 'stt.final', text: 'run the auth suite' }));
    expect(field()).toHaveValue('run the auth suite');
    expect(hasOwnRow()).toBe(true);
    expect(box()).not.toHaveClass('sound-alone');
  });

  it('leaves the words that were typed before it on their own row', async () => {
    const { user, field } = setup(false);
    await user.type(field(), 'after lunch');
    await listening(user);
    expect(hasOwnRow()).toBe(true);
    expect(box()).not.toHaveClass('sound-alone');
  });

  it('is two rows for a dictation whose words appear as they are said', async () => {
    const { user } = setup(true);
    await listening(user);
    expect(hasOwnRow()).toBe(true);
    expect(box()).toHaveClass('dictating');
  });
});

describe('polish after a batch dictation', () => {
  it('asks the model about the words once they land after Done', async () => {
    useSettings.setState({ polishEnabled: true, polishModel: 'gpt-4.1-mini' });
    const asked: { path: string; text: unknown }[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body ?? '{}')) as { text?: unknown };
        asked.push({ path: new URL(String(input), 'http://gateway.test').pathname, text: body.text });
        return new Promise<Response>(() => undefined);
      }),
    );
    const { user, field } = setup(false, true);
    const socket = await listening(user);
    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));

    act(() => socket.deliver({ type: 'stt.final', text: 'um run the the suite' }));

    expect(field()).toHaveValue('um run the the suite');
    await waitFor(() =>
      expect(asked).toContainEqual({ path: '/api/polish', text: 'um run the the suite' }),
    );
    expect(screen.getByText(strings.voice.polishing)).toBeInTheDocument();
  });
});

/**
 * Chinese and Japanese are typed through an input method, which
 * holds marked text while it composes. Words that arrive then wait for the
 * composition to end, committed or cancelled, and land after it.
 */
describe('words that arrive while an input method composes', () => {
  it('wait for the composition in a field that was taken over, then follow it', async () => {
    const { user, field } = setup(false);
    const socket = await listening(user);
    await user.click(field());
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));

    fireEvent.compositionStart(field());
    fireEvent.change(field(), { target: { value: 'ni' } });
    act(() => socket.deliver({ type: 'stt.final', text: 'the words' }));
    expect(field()).toHaveValue('ni');

    fireEvent.change(field(), { target: { value: '你' } });
    fireEvent.compositionEnd(field());

    await waitFor(() => expect(field()).toHaveValue('你 the words'));
  });

  it('wait in the open composer too, after Done', async () => {
    const { user, field } = setup(false);
    const socket = await listening(user);
    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));

    fireEvent.compositionStart(field());
    act(() => socket.deliver({ type: 'stt.final', text: 'the words' }));
    expect(field()).toHaveValue('');

    fireEvent.compositionEnd(field());
    await waitFor(() => expect(field()).toHaveValue('the words'));
  });
});

describe('words held for a composition when the composer goes', () => {
  it('still land in the draft, after it has gone', async () => {
    const { user, field, unmount } = setup(false);
    const socket = await listening(user);
    await user.click(field());
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    fireEvent.compositionStart(field());
    act(() => socket.deliver({ type: 'stt.final', text: 'the words' }));

    await act(async () => {
      unmount();
      await Promise.resolve();
    });

    expect(useDrafts.getState().drafts[KEY]?.text).toBe('the words');
  });

  it('write and polish nothing once the account has signed out', async () => {
    useSettings.setState({ polishEnabled: true, polishModel: 'gpt-4.1-mini' });
    const asked: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        asked.push(String(input));
        return new Promise<Response>(() => undefined);
      }),
    );
    const { user, field, unmount } = setup(false, true);
    await user.click(field());
    await user.keyboard('old account text');
    const socket = await listening(user);
    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    await waitFor(() => expect(socket.said('stt.stop')).toBe(true));
    fireEvent.compositionStart(field());
    act(() => socket.deliver({ type: 'stt.final', text: 'secret words' }));

    act(() => {
      useDictationJobs.getState().reset();
      useDrafts.getState().reset();
    });
    await act(async () => {
      unmount();
      await Promise.resolve();
    });

    expect(useDrafts.getState().drafts).toEqual({});
    expect(useDictationJobs.getState().jobs).toEqual({});
    expect(asked).toEqual([]);
  });
});

describe('a gateway that streams, or does not say', () => {
  it.each([true, undefined])('dictates live as before (streaming: %s)', async (streaming) => {
    const { user, field } = setup(streaming);
    const socket = await listening(user);

    expect(new URL(socket.url).search).toBe('');
    expect(screen.getByText(strings.voice.transcribing)).toBeInTheDocument();

    act(() => socket.deliver({ type: 'stt.partial', text: 'live words' }));
    expect(field()).toHaveValue('live words');
  });
});
