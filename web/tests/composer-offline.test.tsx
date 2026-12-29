/**
 * The composer of a conversation whose computer goes offline while it is open
 * (`docs/DESIGN.md` § "The composer"). What only the computer can do is not offered
 * before it is back: Stop, on the round button and in the menu beside it, and Take
 * over with the line on how to write in both places. What the person has here stays:
 * the draft and its files, the messages in line, and a dictation, which goes through
 * the gateway and is spoken to its end. A gateway out of reach is another matter
 * (chat-page-connection.test.tsx).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent, codexAgent } from '../mock/fixtures';
import { attachHint } from '../src/features/chat/attach';
import { MAX_CARRIED_BYTES, type AttachmentDraft } from '../src/features/chat/attachments';
import { Composer } from '../src/features/chat/Composer';
import { RequestError } from '../src/lib/ws';
import type { AgentInfo, QueuedMessage, Session } from '../src/protocol/types';
import { forgetConsents } from '../src/stores/aiConsent';
import { useDevices } from '../src/stores/devices';
import { useDictationJobs } from '../src/stores/dictationJobs';
import { useDrafts } from '../src/stores/drafts';
import { sessionKey } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { olderComputers } from './olderComputers';
import { pressClock } from './pressClock';
import { stubSpeech, unstubSpeech, type Speech, type SpeechSocket } from './speechGateway';
import { agreedToVoice, VOICE_ACCOUNT } from './voiceConsent';

const running: Session = {
  session_id: 'ses-1',
  device_id: 'dev-1',
  agent: 'claude',
  title: 'Fix flaky auth test',
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'running',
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

const KEY = sessionKey(running.device_id, running.session_id);
const FILE: AttachmentDraft = { name: 'trace.log', mime: 'text/plain', size: 4, data_base64: 'AAAA' };
const QUEUE: QueuedMessage[] = [
  { id: 'q-1', text: 'Then run the full test suite.', ts: 1_000 },
  { id: 'q-2', text: 'After that, bump Vite.', ts: 2_000 },
];

interface Shown {
  online: boolean;
  session: Partial<Session>;
  agent: AgentInfo;
  queue: QueuedMessage[];
  /** The gateway's words come while they are being said. */
  streaming: boolean;
}

function setup(first: Partial<Shown> = {}) {
  let shown: Shown = {
    online: true,
    session: {},
    agent: claudeAgent,
    queue: [],
    streaming: true,
    ...first,
  };
  const onSend = vi.fn().mockResolvedValue(undefined);
  const onStop = vi.fn();
  const onTakeover = vi.fn();
  const page = () => (
    <Composer
      session={{ ...running, agent: shown.agent.agent, ...shown.session }}
      agent={shown.agent}
      deviceOnline={shown.online}
      queue={shown.queue}
      question={null}
      sttEnabled
      sttStreaming={shown.streaming}
      onSend={onSend}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeQueued={vi.fn().mockResolvedValue(undefined)}
      onTakeover={onTakeover}
      stopping={false}
      onStop={onStop}
    />
  );
  const view = render(page());
  const show = (next: Partial<Shown>) => {
    shown = { ...shown, ...next };
    view.rerender(page());
  };
  return {
    user: userEvent.setup(),
    onSend,
    onStop,
    onTakeover,
    show,
    goOffline: () => show({ online: false }),
    comeBack: () => show({ online: true }),
  };
}

const round = () => document.querySelector<HTMLButtonElement>('.round-btn')!;
const named = (name: string) => screen.queryByRole('button', { name });
const more = () => named(strings.compose.more);
const mic = () => screen.getByRole('button', { name: strings.compose.dictate });
const menu = () =>
  [...document.querySelectorAll('.menu .menu-item')].map((item) => item.textContent);
/** What is said over the field. */
const over = () => [...document.querySelectorAll('.composer-note')].map((note) => note.textContent);

/** The round button is Send, and there is nobody to send to. */
function expectNothingToPress(): void {
  expect(round()).toHaveAccessibleName(strings.compose.send);
  expect(round()).toBeDisabled();
  expect(more()).toBeNull();
  expect(named(strings.compose.stop)).toBeNull();
}

let speech: Speech;

beforeEach(() => {
  agreedToVoice();
  speech = stubSpeech();
  useDictationJobs.getState().reset();
  useSettings.setState({ language: 'en', polishEnabled: false });
});

afterEach(() => {
  unstubSpeech();
  vi.restoreAllMocks();
});

describe('a turn that was under way', () => {
  it.each(['starting', 'running', 'needs_approval', 'needs_input'] as const)(
    'in %s cannot be stopped until the computer is back',
    async (state) => {
      const clock = pressClock();
      const { user, onStop, goOffline, comeBack } = setup({ session: { state } });
      const button = round();
      expect(button).toHaveAccessibleName(strings.compose.stop);

      goOffline();
      expectNothingToPress();
      expect(button).toHaveAttribute('data-tone', 'quiet');
      expect(field()).toHaveAttribute('placeholder', strings.compose.offline);
      await user.click(button);
      expect(onStop).not.toHaveBeenCalled();

      comeBack();
      // One button through all of it, in the one place.
      expect(round()).toBe(button);
      expect(button).toHaveAccessibleName(strings.compose.stop);
      clock.later();
      await user.click(button);
      expect(onStop).toHaveBeenCalledOnce();
    },
  );

  it('is not there to be stopped if it ended meanwhile', () => {
    const { goOffline, show } = setup();
    goOffline();
    show({ online: true, session: { state: 'idle' } });
    expectNothingToPress();
    expect(field()).toBeEnabled();
  });

  it('has no menu beside a draft, which waits with its files', async () => {
    const { user, onSend, goOffline, comeBack } = setup();
    await user.type(field(), 'and lint');
    act(() => useDrafts.getState().addAttachments(KEY, [FILE]));
    await user.click(more()!);
    expect(menu()).toEqual([strings.compose.now, strings.compose.stop]);

    goOffline();
    expectNothingToPress();
    expect(menu()).toEqual([]);
    expect(field()).toHaveValue('and lint');
    expect(screen.getByText(FILE.name)).toBeInTheDocument();

    comeBack();
    expect(field()).toHaveValue('and lint');
    expect(screen.getByText(FILE.name)).toBeInTheDocument();
    expect(round()).toBeEnabled();
    // It is there again, and opens when it is asked to.
    expect(menu()).toEqual([]);
    await user.click(more()!);
    expect(menu()).toEqual([strings.compose.now, strings.compose.stop]);
    expect(onSend).not.toHaveBeenCalled();
  });

  it('keeps the messages behind it in line, to be edited once the computer is back', async () => {
    const { user, goOffline, comeBack } = setup({ queue: QUEUE });
    const list = () => document.querySelector<HTMLElement>('.up-next')!;
    const editable = () =>
      QUEUE.filter(({ text }) => within(list()).queryByRole('button', { name: text })).length;
    await user.click(named(strings.composer.upNextCount(QUEUE.length))!);
    expect(editable()).toBe(QUEUE.length);

    goOffline();
    expectNothingToPress();
    expect(named(strings.composer.upNextCount(QUEUE.length))).toBeInTheDocument();
    for (const { text } of QUEUE) expect(within(list()).getByText(text)).toBeInTheDocument();
    expect(editable()).toBe(0);

    comeBack();
    expect(named(strings.compose.stop)).toBeEnabled();
    expect(editable()).toBe(QUEUE.length);
  });
});

describe('what went wrong', () => {
  const said = () => [...document.querySelectorAll('[role=alert] p')].map((line) => line.textContent);
  /** The list of computers, by which what waits with a draft goes. The page hands down the same. */
  const listed = (online: boolean) => {
    const computer = { ...olderComputers[0]!, device_id: running.device_id, online };
    act(() => useDevices.setState({ devices: [computer] }));
  };

  /**
   * A message comes back from a computer that has just gone, over what was written since, if
   * anything was, and a file is too large to take.
   */
  async function twoFailures(since = '') {
    listed(true);
    const composer = setup({ session: { state: 'idle' } });
    let refuse: (reason: unknown) => void = () => undefined;
    composer.onSend.mockReturnValueOnce(new Promise((_, reject) => (refuse = reject)));
    await composer.user.type(field(), 'and lint');
    await composer.user.click(round());
    if (since !== '') await composer.user.type(field(), since);
    await act(async () => refuse(new RequestError({ code: 'device_offline', message: '' })));
    expect(said()).toEqual([strings.errors.deviceOffline]);

    const large = new File(['x'], 'trace.log');
    Object.defineProperty(large, 'size', { value: MAX_CARRIED_BYTES + 1 });
    await composer.user.upload(document.querySelector<HTMLInputElement>('input[type=file]')!, large);
    await waitFor(() => expect(said()).toHaveLength(2));
    return { ...composer, both: said() };
  }

  afterEach(() => useDevices.setState({ devices: [] }));

  it.each([
    ['its own words', '', 'and lint'],
    ['its own words in front of newer ones', 'and bump Vite', 'and lint\n\nand bump Vite'],
  ])('is said over %s until the computer is back, and then without that it is offline', async (_, since, words) => {
    const { both, goOffline, comeBack } = await twoFailures(since);
    goOffline();
    listed(false);
    expect(said()).toEqual(both);

    comeBack();
    listed(true);
    expect(said()).toEqual([expect.stringContaining('trace.log')]);
    expect(field()).toHaveValue(words);
  });

  it('stays as it is while the computer was never said to be offline', async () => {
    const { both, show } = await twoFailures();
    show({ online: true, session: { state: 'running' } });
    listed(true);
    expect(said()).toEqual(both);
  });
});

describe('a session its terminal has', () => {
  const takeOver = () => named(strings.compose.takeOver);

  it('cannot be taken over, nor says how to share it, until the computer is back', async () => {
    const { user, onTakeover, goOffline, comeBack } = setup({ session: { control: 'terminal' } });
    const hint = attachHint(claudeAgent, undefined);
    expect(takeOver()).toBeInTheDocument();
    expect(over()).toEqual([hint]);
    expect(field()).toHaveAttribute('placeholder', strings.compose.terminal);

    goOffline();
    expect(takeOver()).toBeNull();
    expect(over()).toEqual([]);
    expect(field()).toHaveAttribute('placeholder', strings.compose.offline);
    expectNothingToPress();
    expect(mic()).toBeDisabled();

    comeBack();
    expect(over()).toEqual([hint]);
    expect(field()).toHaveAttribute('placeholder', strings.compose.terminal);
    await user.click(takeOver()!);
    expect(onTakeover).toHaveBeenCalledOnce();
  });

  it('says how to share it again too where nothing can be taken over', () => {
    expect(codexAgent.capabilities).not.toContain('takeover');
    const { goOffline, comeBack } = setup({ agent: codexAgent, session: { control: 'terminal' } });
    const hint = attachHint(codexAgent, undefined);
    expect(over()).toEqual([hint]);

    goOffline();
    expect(over()).toEqual([]);
    expect(field()).toHaveAttribute('placeholder', strings.compose.offline);

    comeBack();
    expect(over()).toEqual([hint]);
    expect(takeOver()).toBeNull();
  });
});

describe('a dictation', () => {
  /** Presses the microphone, and gives back the gateway's end of it once it listens. */
  async function dictate(user: ReturnType<typeof userEvent.setup>): Promise<SpeechSocket> {
    await user.click(mic());
    await waitFor(() => expect(named(strings.voice.done)).toBeEnabled());
    return speech.dialled.at(-1)!;
  }
  const hear = (gateway: SpeechSocket, type: 'stt.partial' | 'stt.final', text: string) =>
    act(() => gateway.deliver({ type, text }));

  it.each([
    ['whose words are written as they are said', true, 'after lunch run the auth'],
    ['whose words come at its end', false, 'after lunch'],
  ])('%s is spoken to its end, and waits for the computer', async (_, streaming, meanwhile) => {
    const { user, onSend, goOffline, comeBack } = setup({ streaming });
    await user.type(field(), 'after lunch');
    act(() => useDrafts.getState().addAttachments(KEY, [FILE]));
    const gateway = await dictate(user);
    hear(gateway, 'stt.partial', 'run the');

    goOffline();
    expect(speech.microphone.open).toBe(1);
    expect(more()).toBeNull();
    hear(gateway, 'stt.partial', 'run the auth');
    expect(field()).toHaveValue(meanwhile);

    await user.click(named(strings.voice.done)!);
    await waitFor(() => expect(gateway.said('stt.stop')).toBe(true));
    hear(gateway, 'stt.final', 'run the auth suite');
    expect(speech.microphone.open).toBe(0);
    expect(field()).toHaveValue('after lunch run the auth suite');
    expectNothingToPress();

    comeBack();
    expect(field()).toHaveValue('after lunch run the auth suite');
    expect(screen.getByText(FILE.name)).toBeInTheDocument();
    expect(round()).toBeEnabled();
    expect(onSend).not.toHaveBeenCalled();
  });

  it('can still be cancelled, which leaves what was typed before it', async () => {
    const clock = pressClock();
    const { user, goOffline } = setup();
    await user.type(field(), 'after lunch');
    const gateway = await dictate(user);
    hear(gateway, 'stt.partial', 'run the');

    goOffline();
    clock.later();
    await user.click(named(strings.a11y.choice(strings.common.cancel, strings.compose.dictate))!);
    expect(speech.microphone.open).toBe(0);
    expect(field()).toHaveValue('after lunch');
    expectNothingToPress();
  });

  it('goes on under a press on the field, which there is no having back yet', async () => {
    const { user, goOffline, comeBack } = setup();
    await dictate(user);
    const cell = field().closest('.composer-field')!;

    goOffline();
    fireEvent.pointerDown(cell);
    expect(speech.microphone.open).toBe(1);

    comeBack();
    fireEvent.pointerDown(cell);
    expect(speech.microphone.open).toBe(0);
  });

  it('ends where the terminal takes the session, with the words it had', async () => {
    const { user, show } = setup();
    const gateway = await dictate(user);
    hear(gateway, 'stt.partial', 'run the');

    show({ session: { control: 'terminal' } });
    expect(speech.microphone.open).toBe(0);
    expect(named(strings.voice.done)).toBeNull();
    expect(field()).toHaveValue('run the');
  });

  it('begins only once the computer is back, however late it is agreed to', async () => {
    forgetConsents(VOICE_ACCOUNT);
    const { user, goOffline, comeBack } = setup();
    await user.click(mic());
    const agree = screen.getByRole('button', { name: strings.consent.agree });

    goOffline();
    await user.click(agree);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(mic()).toBeDisabled();
    expect(speech.microphone.asked).toBe(0);

    comeBack();
    await dictate(user);
    expect(speech.microphone.open).toBe(1);
  });
});
