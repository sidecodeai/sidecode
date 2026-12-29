/**
 * Done, the spinner after it and Send are one button, and Enter is Send. What they would send comes
 * into the field by itself meanwhile, and a dictation never sends itself. So a second press on Done,
 * however it is made, gets no further than the draft, while someone who looks first is not held up
 * (`useSendGuard`). The new session's page has the same in start-dictation.test.tsx. The real
 * dictation controller and job store run here, over a fake gateway and a silent microphone.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { Composer } from '../src/features/chat/Composer';
import { SEND_DELAY_MS } from '../src/features/chat/useImeGuard';
import type { Send } from '../src/features/chat/useQueuedEdit';
import type { QueuedMessage, Session } from '../src/protocol/types';
import { useDictationJobs } from '../src/stores/dictationJobs';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { json } from './json';
import { pressClock } from './pressClock';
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

const QUEUED: QueuedMessage = { id: 'q-1', text: 'Then run the full test suite.', ts: 1_000 };

let speech: Speech;
let clock: ReturnType<typeof pressClock>;
let user: ReturnType<typeof userEvent.setup>;

beforeEach(() => {
  agreedToVoice();
  speech = stubSpeech();
  clock = pressClock();
  user = userEvent.setup();
  useDictationJobs.getState().reset();
  useSettings.setState({ language: 'en', polishEnabled: false });
});

afterEach(() => {
  vi.restoreAllMocks();
  unstubSpeech();
  useSettings.setState({ polishEnabled: false, polishModel: '' });
});

interface Shown {
  /** Whether the words appear as they are said, or all at once after Done (A57). */
  streaming?: boolean;
  state?: Session['state'];
  queue?: QueuedMessage[];
  onSend?: Send;
}

function setup({ streaming = true, state = 'idle', queue = [], onSend }: Shown = {}) {
  const sending = vi.fn<Send>(onSend ?? (() => Promise.resolve()));
  render(
    <Composer
      session={{ ...session, state }}
      agent={claudeAgent}
      deviceOnline
      queue={queue}
      question={null}
      sttEnabled
      sttStreaming={streaming}
      polishEnabled
      polishContext={() => []}
      onSend={sending}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeQueued={() => Promise.resolve()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />,
  );
  return { onSend: sending };
}

/** The polish model, which answers when it is told to. */
function polishes(): { answer: (text: string) => Promise<void>; fail: () => Promise<void> } {
  let resolve: (response: Response) => void = () => undefined;
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((given) => (resolve = given))));
  useSettings.setState({ polishEnabled: true, polishModel: 'gpt-4.1-mini' });
  const reply = (response: Response) => act(async () => resolve(response));
  return {
    answer: (text) => reply(json({ text })),
    fail: () => reply(json({ error: { code: 'upstream', message: 'provider' } }, 502)),
  };
}

const round = () => document.querySelector<HTMLButtonElement>('.round-btn')!;
const isSend = () => expect(round()).toHaveAccessibleName(strings.compose.send);

/** Presses the microphone, and returns its socket once it listens. */
async function listen(): Promise<SpeechSocket> {
  await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
  await waitFor(() => expect(round()).toHaveAccessibleName(strings.voice.done));
  await waitFor(() => expect(round()).toBeEnabled());
  return speech.dialled.at(-1)!;
}
const told = (socket: SpeechSocket) => waitFor(() => expect(socket.said('stt.stop')).toBe(true));
const partial = (socket: SpeechSocket, text: string) =>
  act(() => socket.deliver({ type: 'stt.partial', text }));
const land = (socket: SpeechSocket, text: string) =>
  act(() => socket.deliver({ type: 'stt.final', text }));

/** Longer than a plain Enter waits before it counts. */
const aMoment = () =>
  act(() => new Promise<void>((resolve) => setTimeout(resolve, SEND_DELAY_MS + 20)));

/** Enter, five times a second for two seconds. */
async function hammer(): Promise<void> {
  for (let pressed = 0; pressed < 10; pressed += 1) {
    clock.pass(200);
    await user.keyboard('{Enter}');
    if (document.activeElement === field()) await aMoment();
  }
}

/** The key goes on being held, for which a browser clicks the button again and again unless told not to. */
function holdOn(): void {
  for (let repeated = 0; repeated < 20; repeated += 1) {
    clock.pass(100);
    if (fireEvent.keyDown(round(), { key: 'Enter', repeat: true })) fireEvent.click(round());
  }
}

describe.each([
  ['as they are said', true],
  ['all at once after it', false],
])('Done pressed twice, when the words come %s', (_when, streaming) => {
  it('leaves them in the field, and the next press after a look sends them', async () => {
    const { onSend } = setup({ streaming });
    const socket = await listen();
    await user.click(round());
    await told(socket);
    land(socket, 'run the auth suite');
    isSend();

    await user.click(round());
    expect(onSend).not.toHaveBeenCalled();
    expect(field()).toHaveValue('run the auth suite');

    clock.later();
    await user.click(round());
    expect(onSend).toHaveBeenCalledExactlyOnceWith('run the auth suite', [], 'auto');
  });

  it('does so for a key as well, however often it is pressed', async () => {
    const { onSend } = setup({ streaming });
    const socket = await listen();
    act(() => round().focus());
    await user.keyboard('{Enter}');
    await told(socket);
    land(socket, 'run the auth suite');
    isSend();

    await hammer();
    expect(onSend).not.toHaveBeenCalled();
    clock.later();
    await user.keyboard('{Enter}');
    expect(onSend).toHaveBeenCalledExactlyOnceWith('run the auth suite', [], 'auto');
  });

  it('and however long it is held', async () => {
    const { onSend } = setup({ streaming });
    const socket = await listen();
    act(() => round().focus());
    await user.keyboard('{Enter>}');
    await told(socket);
    land(socket, 'run the auth suite');

    clock.later();
    holdOn();
    expect(onSend).not.toHaveBeenCalled();
    await user.keyboard('{/Enter}{Enter}');
    expect(onSend).toHaveBeenCalledExactlyOnceWith('run the auth suite', [], 'auto');
  });
});

describe('Done pressed again once the model has had the words (A29)', () => {
  async function untilPolishing(): Promise<void> {
    const socket = await listen();
    await user.click(round());
    await told(socket);
    land(socket, 'um run the the auth suite');
    // The spinner is pressed too, for as long as the model takes.
    clock.later();
    await user.click(round());
    expect(round()).toHaveAccessibleName(strings.voice.polishing);
  }

  it('leaves its version in the field', async () => {
    const model = polishes();
    const { onSend } = setup();
    await untilPolishing();
    await model.answer('Run the auth suite.');
    isSend();

    await user.click(round());
    expect(onSend).not.toHaveBeenCalled();
    clock.later();
    await user.click(round());
    expect(onSend).toHaveBeenCalledExactlyOnceWith('Run the auth suite.', [], 'auto');
  });

  it('leaves the spoken ones there when it could not be asked', async () => {
    const model = polishes();
    const { onSend } = setup();
    await untilPolishing();
    await model.fail();
    isSend();

    await user.click(round());
    expect(onSend).not.toHaveBeenCalled();
    expect(field()).toHaveValue('um run the the auth suite');
  });
});

describe('Enter in the field', () => {
  it('sends no words that came while it was pressed again and again', async () => {
    const { onSend } = setup({ streaming: false });
    const socket = await listen();
    // Reaching for the field is Done, and Enter waits for the words like the button.
    await user.click(field());
    await told(socket);
    await user.keyboard('{Enter}');
    await aMoment();
    land(socket, 'run the auth suite');

    await hammer();
    expect(onSend).not.toHaveBeenCalled();
    clock.later();
    await user.keyboard('{Enter}');
    await waitFor(() =>
      expect(onSend).toHaveBeenCalledExactlyOnceWith('run the auth suite', [], 'auto'),
    );
  });

  it('sends no words that came under the typing that did not wait for them', async () => {
    const { onSend } = setup({ streaming: false });
    const socket = await listen();
    await user.click(field());
    await told(socket);
    await user.keyboard('typed first');
    land(socket, 'then said');
    await user.keyboard('{Enter}');
    await aMoment();
    expect(onSend).not.toHaveBeenCalled();
    expect(field()).toHaveValue('typed first then said');

    clock.later();
    await user.keyboard('{Enter}');
    await waitFor(() =>
      expect(onSend).toHaveBeenCalledExactlyOnceWith('typed first then said', [], 'auto'),
    );
  });

  it.each([
    ['the button was pressed', () => user.click(round())],
    ['the field was reached for', () => user.click(field())],
  ])('sends no words an input method kept waiting, after %s', async (_how, end) => {
    const { onSend } = setup({ streaming: false });
    const socket = await listen();
    await end();
    await told(socket);
    act(() => field().focus());
    fireEvent.compositionStart(field());
    land(socket, 'run the auth suite');
    clock.later();
    expect(field()).toHaveValue('');

    fireEvent.compositionEnd(field());
    await waitFor(() => expect(field()).toHaveValue('run the auth suite'));
    await user.keyboard('{Enter}');
    await aMoment();
    expect(onSend).not.toHaveBeenCalled();

    clock.later();
    await user.keyboard('{Enter}');
    await waitFor(() => expect(onSend).toHaveBeenCalledOnce());
  });

  it.each([
    ['said and seen', true, 'run the auth suite twice'],
    ['still on their way', false, 'twice'],
  ])('sends at once what was typed over words %s', async (_which, streaming, sent) => {
    const { onSend } = setup({ streaming });
    const socket = await listen();
    if (streaming) partial(socket, 'run the auth suite');
    act(() => field().focus());
    await user.keyboard(streaming ? ' twice{Enter}' : 'twice{Enter}');
    await waitFor(() => expect(onSend).toHaveBeenCalledExactlyOnceWith(sent, [], 'auto'));
  });
});

describe('Send where Done was a moment ago', () => {
  it('takes no press that a brush over the field made of it', async () => {
    const { onSend } = setup();
    const socket = await listen();
    partial(socket, 'run the auth suite');
    // On its way to Done the finger touched the field, which ends a dictation too.
    fireEvent.pointerDown(field());
    isSend();
    await user.click(round());
    expect(onSend).not.toHaveBeenCalled();
    expect(field()).toHaveValue('run the auth suite');

    clock.later();
    await user.click(round());
    expect(onSend).toHaveBeenCalledOnce();
  });

  it('takes none that was meant for a dictation which failed just before', async () => {
    const { onSend } = setup();
    const socket = await listen();
    partial(socket, 'run the auth');
    act(() => socket.deliver({ type: 'stt.error', code: 'upstream', message: 'upstream' }));
    isSend();
    await user.click(round());
    expect(onSend).not.toHaveBeenCalled();
  });

  it('nor does the menu beside it interrupt with words that have just come', async () => {
    const { onSend } = setup({ streaming: false, state: 'running' });
    const socket = await listen();
    await user.click(round());
    await told(socket);
    await user.click(screen.getByRole('button', { name: strings.compose.more }));
    land(socket, 'stop and do this instead');

    await user.click(screen.getByRole('button', { name: strings.compose.now }));
    expect(onSend).not.toHaveBeenCalled();
    clock.later();
    await user.click(screen.getByRole('button', { name: strings.compose.more }));
    await user.click(screen.getByRole('button', { name: strings.compose.now }));
    expect(onSend).toHaveBeenCalledExactlyOnceWith('stop and do this instead', [], 'interrupt');
  });
});

/** A43: the draft that was set aside, dictated words in it maybe, is back as soon as the edit has gone. */
describe('an edited queued message sent with two presses', () => {
  it.each(['pointer', 'key'] as const)('goes back alone, by the %s', async (by) => {
    const { onSend } = setup({ state: 'running', queue: [QUEUED] });
    await user.click(field());
    await user.keyboard('half a thought');
    await user.click(screen.getByRole('button', { name: strings.composer.upNextCount(1) }));
    await user.click(screen.getByRole('button', { name: QUEUED.text }));
    await waitFor(() => expect(field()).toHaveValue(QUEUED.text));

    const press = async () => {
      if (by === 'pointer') await user.click(round());
      else {
        await user.keyboard('{Enter}');
        await aMoment();
      }
    };
    await press();
    await waitFor(() => expect(field()).toHaveValue('half a thought'));
    await press();
    expect(onSend).toHaveBeenCalledExactlyOnceWith(QUEUED.text, [], 'queue', 1_000);

    clock.later();
    await press();
    expect(onSend).toHaveBeenLastCalledWith('half a thought', [], 'auto');
  });
});
