/**
 * A message that is refused while the person writes the next one (`docs/DESIGN.md` § "The composer",
 * **What comes back never writes over anything**). It comes back in front of their words, and they go
 * on writing where they were. Which words end up where is in `fixtures/interface/composer.json`.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { RequestError } from '../src/lib/ws';
import type { Session } from '../src/protocol/types';
import { useDictationJobs, type TranscriptSink } from '../src/stores/dictationJobs';
import { draftOf, useDrafts } from '../src/stores/drafts';
import { stepTo } from '../src/stores/inputHistory';
import { sessionKey } from '../src/stores/sessions';
import { strings } from '../src/strings';
import type * as ReactModule from 'react';
import type { ComponentProps } from 'react';
import type * as LevelFeedModule from '../src/features/voice/levelFeed';
import { composerField as field } from './composerField';
import { pressClock } from './pressClock';
import { agreedToVoice } from './voiceConsent';

/** A dictation without a microphone. Like the controller, it hands itself over when its page is left. */
const voice = vi.hoisted(() => ({ publish: (_text: string, _isFinal: boolean): void => undefined }));
vi.mock('../src/features/voice/useVoice', async () => {
  const { useEffect, useRef, useState } = await vi.importActual<typeof ReactModule>('react');
  const { LevelFeed } = await vi.importActual<typeof LevelFeedModule>('../src/features/voice/levelFeed');
  return {
    useVoice: (options: {
      onTranscript: (text: string, isFinal: boolean) => void;
      onDetach: () => TranscriptSink | null;
    }) => {
      const [state, setState] = useState('idle');
      const [levels] = useState(() => new LevelFeed());
      const detach = useRef(options.onDetach);
      detach.current = options.onDetach;
      useEffect(() => () => void detach.current(), []);
      voice.publish = (text, isFinal) => {
        options.onTranscript(text, isFinal);
        if (isFinal) setState('idle');
      };
      return {
        state,
        mode: 'live',
        levels,
        elapsedMs: 0,
        error: null,
        start: () => setState('listening'),
        done: () => setState('finishing'),
        cancel: () => setState('idle'),
        takeover: () => setState('idle'),
        dismissError: () => setState('idle'),
      };
    },
  };
});

const { Composer } = await import('../src/features/chat/Composer');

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
const KEY = sessionKey(session.device_id, session.session_id);
const SENT = 'fix the flaky test';
const NEWER = 'what does CI say?';
const BOTH = `${SENT}\n\n${NEWER}`;

let clock: ReturnType<typeof pressClock>;
/** Refuses the messages that are out, the first of them first. */
let refusals: (() => void)[];
let onSend: ReturnType<typeof vi.fn<(text: string) => Promise<void>>>;

const draft = () => draftOf(KEY)(useDrafts.getState());
const said = () => screen.queryAllByRole('alert').map((line) => line.textContent);
const isOffline = expect.stringContaining(strings.errors.deviceOffline);
const press = (name: string) => userEvent.setup().click(screen.getByRole('button', { name }));
const write = (text: string) => fireEvent.change(field(), { target: { value: text } });
const refuse = () => act(async () => refusals.shift()!());
/** A task later, which is when the field lets in what waited for an input method. */
const nextTask = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)));

/** The field, its caret between these two or its selection from one to the other. */
function select(start: number, end = start, direction?: 'backward'): void {
  field().focus();
  field().setSelectionRange(start, end, direction);
}
const selected = () => {
  const { selectionStart, selectionEnd, value } = field();
  return value.slice(selectionStart, selectionEnd);
};
/** The words with the caret in them. */
const caret = () => {
  const { selectionStart, selectionEnd, value } = field();
  expect(selectionEnd).toBe(selectionStart);
  return `${value.slice(0, selectionStart)}|${value.slice(selectionStart)}`;
};

function open(props: Partial<ComponentProps<typeof Composer>> = {}) {
  return render(
    <>
      <Composer
        session={session}
        agent={claudeAgent}
        deviceOnline
        queue={[]}
        question={null}
        sttEnabled
        {...props}
        onSend={onSend}
        onAnswer={vi.fn().mockResolvedValue(undefined)}
        onSetOption={vi.fn()}
        onRemoveQueued={vi.fn()}
        onTakeover={vi.fn()}
        stopping={false}
        onStop={vi.fn()}
      />
      <input aria-label="elsewhere" />
    </>,
  );
}

/** Sends one message, whose answer is still to come, and lets go of the button. */
async function send(text: string): Promise<void> {
  write(text);
  await press(strings.compose.send);
  clock.later();
  expect(field()).toHaveValue('');
}

beforeEach(() => {
  agreedToVoice();
  useDictationJobs.getState().reset();
  clock = pressClock();
  refusals = [];
  onSend = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        refusals.push(() => reject(new RequestError({ code: 'device_offline', message: '' })));
      }),
  );
});

describe('the caret, when a message comes back in front of the words', () => {
  beforeEach(async () => {
    open();
    await send(SENT);
  });

  it('stays where it was in them, and the field keeps the focus', async () => {
    write(NEWER);
    select('what'.length);
    await refuse();
    expect(caret()).toBe(`${SENT}\n\nwhat| does CI say?`);
    expect(field()).toHaveFocus();
    expect(said()).toEqual([isOffline]);
  });

  it.each([
    ['before the first letter', 0, `${SENT}\n\n|${NEWER}`],
    ['behind the last', NEWER.length, `${BOTH}|`],
  ])('stays %s', async (_, at, after) => {
    write(NEWER);
    select(at);
    await refuse();
    expect(caret()).toBe(after);
  });

  it('stays the selection that it is, whichever way it was drawn', async () => {
    write(NEWER);
    select(5, 9, 'backward');
    await refuse();
    expect(selected()).toBe('does');
    expect(field().selectionDirection).toBe('backward');
  });

  it('stands behind what came back where nothing has been written yet', async () => {
    select(0);
    await refuse();
    expect(caret()).toBe(`${SENT}|`);
  });

  it('stays in the one that came back before, when another goes behind that', async () => {
    write(NEWER);
    await send(NEWER);
    await refuse();
    select('fix'.length);
    await refuse();
    expect(caret()).toBe(`fix| the flaky test\n\n${NEWER}`);
  });

  it('stays in the words when two come back at once', async () => {
    await send('and the slow one');
    write(NEWER);
    select('what'.length);
    await act(async () => {
      for (const one of refusals) one();
    });
    expect(caret()).toBe(`${SENT}\n\nand the slow one\n\nwhat| does CI say?`);
  });

  it('is not called for by a field that nobody is in', async () => {
    write(NEWER);
    screen.getByLabelText('elsewhere').focus();
    const setSelection = vi.spyOn(HTMLTextAreaElement.prototype, 'setSelectionRange');
    await refuse();
    expect(field()).toHaveValue(BOTH);
    expect(screen.getByLabelText('elsewhere')).toHaveFocus();
    expect(setSelection).not.toHaveBeenCalled();
  });

  // jsdom has no layout, so the field is told how high its words are.
  it('stays at its height in a field that scrolls', async () => {
    write(NEWER);
    select(4);
    let top = 60;
    const heights = { scrollHeight: () => (field().value === NEWER ? 300 : 344), clientHeight: () => 176 };
    for (const [name, get] of Object.entries(heights)) Object.defineProperty(field(), name, { configurable: true, get });
    Object.defineProperty(field(), 'scrollTop', { configurable: true, get: () => top, set: (to: number) => (top = to) });
    await refuse();
    expect(field()).toHaveValue(BOTH);
    expect(top).toBe(104);
  });
});

describe('a press of Send', () => {
  beforeEach(async () => {
    open();
    await send(SENT);
    write(NEWER);
    await refuse();
    onSend.mockClear();
  });

  it('that was on its way sends nothing nobody has seen', async () => {
    await press(strings.compose.send);
    expect(onSend).not.toHaveBeenCalled();
    expect(field()).toHaveValue(BOTH);
  });

  it('sends it all as one message once there was time to look at it', async () => {
    clock.later();
    await press(strings.compose.send);
    expect(onSend).toHaveBeenCalledExactlyOnceWith(BOTH, [], 'auto');
    expect(said()).toEqual([]);
  });
});

describe('a message that comes back while an input method composes', () => {
  beforeEach(async () => {
    const { unmount } = open();
    leave = unmount;
    await send(SENT);
    await send('and the slow one');
    write('kan');
    fireEvent.compositionStart(field());
  });
  let leave: () => void;

  it('waits, reason and all, and goes in behind the one before it when that is over', async () => {
    await refuse();
    await refuse();
    write('看 CI');
    expect(field()).toHaveValue('看 CI');
    expect(said()).toEqual([]);

    fireEvent.compositionEnd(field());
    await nextTask();
    expect(field()).toHaveValue(`${SENT}\n\nand the slow one\n\n看 CI`);
    expect(said()).toEqual([isOffline]);
  });

  it('is in the draft of a person who leaves the page in the middle of it', async () => {
    await refuse();
    leave();
    await nextTask();
    expect(draft()).toMatchObject({ text: `${SENT}\n\nkan`, refused: [strings.errors.deviceOffline] });
  });
});

describe('a message that comes back while words are dictated', () => {
  const say = (text: string, isFinal = false) => act(() => voice.publish(text, isFinal));

  it('waits for the last of them', async () => {
    open();
    await send(SENT);
    write('Please');
    await press(strings.compose.dictate);
    say('look');
    await refuse();
    say('look at CI');
    expect(field()).toHaveValue('Please look at CI');
    expect(said()).toEqual([]);

    say('look at CI.', true);
    expect(field()).toHaveValue(`${SENT}\n\nPlease look at CI.`);
    expect(said()).toEqual([isOffline]);
  });

  it('goes in when they are given up', async () => {
    open();
    await send(SENT);
    write('Please');
    await press(strings.compose.dictate);
    say('look');
    await refuse();
    clock.later();
    await press(strings.a11y.choice(strings.common.cancel, strings.compose.dictate));
    expect(field()).toHaveValue(`${SENT}\n\nPlease`);
  });

  it('is in the draft of a person who leaves meanwhile, without the words that were not final', async () => {
    const { unmount } = open();
    await send(SENT);
    write('Please');
    await press(strings.compose.dictate);
    say('look');
    await refuse();
    unmount();
    await nextTask();
    expect(draft().text).toBe(`${SENT}\n\nPlease`);
  });

  it('finds the draft of a person who leaves while they say more to an earlier message', async () => {
    useDrafts.getState().setText(KEY, NEWER);
    useDrafts.getState().setWalked(KEY, stepTo(draft(), { id: 'm1', text: SENT }));
    const { unmount } = open();
    await press(strings.compose.dictate);
    say('and the slow one');
    expect(field()).toHaveValue(`${SENT} and the slow one`);
    unmount();
    expect(draft()).toMatchObject({ text: NEWER, walk: null });
  });

  describe('that come all at once, and were not waited for', () => {
    let words: TranscriptSink;

    beforeEach(async () => {
      open({ sttStreaming: false });
      await send(SENT);
      act(() => {
        const dictation = { base: '', applied: '', plan: null, mode: 'batch', editTs: null } as const;
        words = useDictationJobs.getState().handoff(KEY, dictation);
      });
      fireEvent.change(field(), { target: { value: 'Please' } });
      await refuse();
      expect(field()).toHaveValue('Please');
      expect(said()).toEqual([]);
    });

    it('waits until they are there', () => {
      act(() => words('look at CI.', true));
      expect(field()).toHaveValue(`${SENT}\n\nPlease look at CI.`);
      expect(said()).toEqual([isOffline]);
    });

    it('comes in behind a message that is sent before', async () => {
      onSend.mockClear();
      await press(strings.compose.send);
      expect(onSend).toHaveBeenCalledExactlyOnceWith('Please', [], 'auto');
      expect(field()).toHaveValue(SENT);
      expect(said()).toEqual([isOffline]);
    });
  });
});

/** In front of the words it would be run by the next Send, with them for its argument. */
describe('a command that comes back while the person writes', () => {
  const COMMAND = '/compact keep the plan';
  let onRunCommand: ReturnType<typeof vi.fn<() => Promise<void>>>;

  beforeEach(async () => {
    onRunCommand = vi.fn(() => onSend(''));
    open({ commands: [{ name: 'compact', description: '', argument: 'what to keep' }], onRunCommand });
    await send(COMMAND);
    expect(onRunCommand).toHaveBeenCalledOnce();
  });

  it('goes behind the words, where the next Send leaves it words', async () => {
    write(NEWER);
    select('what'.length);
    await refuse();
    expect(caret()).toBe(`what| does CI say?\n\n${COMMAND}`);
    expect(said()).toEqual([isOffline]);

    onSend.mockClear();
    onRunCommand.mockClear();
    clock.later();
    await press(strings.compose.send);
    expect(onRunCommand).not.toHaveBeenCalled();
    expect(onSend).toHaveBeenCalledExactlyOnceWith(`${NEWER}\n\n${COMMAND}`, [], 'auto');
  });

  // The line begun behind it makes it no longer what came back, which must not be taken for a move of the words.
  it('leaves the caret where it is behind an earlier message that was written on', async () => {
    act(() => useDrafts.getState().refuse(KEY, { text: SENT, attachments: [], reason: null }));
    write(`${SENT}\n`);
    select(SENT.length + 1);
    await refuse();
    expect(caret()).toBe(`${SENT}\n|\n\n${COMMAND}`);
  });

  // Behind the command, the message would be a part of what the command is given.
  it.each([
    ['in the command', COMMAND, 3, `/co|${COMMAND.slice(3)}`],
    ['behind it', COMMAND, COMMAND.length, `${COMMAND}|`],
    ['in the words behind it', `${COMMAND}\n\n${NEWER}`, COMMAND.length + 6, `${COMMAND}\n\nwhat| does CI say?`],
  ])('has a message that comes back after it in front, the caret still %s', async (_, words, at, after) => {
    await send(SENT);
    await refuse();
    write(words);
    select(at);
    await refuse();
    expect(caret()).toBe(`${SENT}\n\n${after}`);

    onRunCommand.mockClear();
    clock.later();
    await press(strings.compose.send);
    expect(onRunCommand).not.toHaveBeenCalled();
  });

  it('can be run again from a field that was empty', async () => {
    await refuse();
    expect(field()).toHaveValue(COMMAND);
    await press(strings.compose.send);
    expect(onRunCommand).toHaveBeenCalledTimes(2);
  });
});

// Refused after its own page has gone, so by nobody the conversation knows of.
it('is no different for the first message of the session', () => {
  open();
  write(NEWER);
  select('what'.length);
  const reason = strings.errors.deviceOffline;
  act(() => useDrafts.getState().refuse(KEY, { text: SENT, attachments: [], reason }));
  expect(caret()).toBe(`${SENT}\n\nwhat| does CI say?`);
  expect(said()).toEqual([isOffline]);
});
