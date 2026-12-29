/**
 * How dictation meets the message field. The controller itself is tested in
 * voice.test.ts; what matters here is the wiring: the mic button starts it,
 * Done leaves the transcript to be edited, Cancel leaves nothing of it, a
 * keystroke takes the field back, and nothing reaches the agent until Send is
 * clicked.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { FIELD_LINE_PX, FIELD_MAX_LINES } from '../src/features/chat/fieldFit';
import { sessionKey } from '../src/stores/sessions';
import { useDrafts } from '../src/stores/drafts';
import { strings } from '../src/strings';
import type * as ReactModule from 'react';
import type * as LevelFeedModule from '../src/features/voice/levelFeed';
import type { Session } from '../src/protocol/types';
import { composerField } from './composerField';
import { pressClock } from './pressClock';
import { agreedToVoice } from './voiceConsent';

const voice = vi.hoisted(() => ({
  publish: null as null | ((text: string, isFinal: boolean) => void),
  elapsedMs: 12_000,
  starts: 0,
}));

vi.mock('../src/features/voice/useVoice', async () => {
  const { useState } = await vi.importActual<typeof ReactModule>('react');
  const { LevelFeed } = await vi.importActual<typeof LevelFeedModule>(
    '../src/features/voice/levelFeed',
  );
  return {
    useVoice: (options: { onTranscript: (text: string, isFinal: boolean) => void }) => {
      const [state, setState] = useState('idle');
      const [levels] = useState(() => new LevelFeed());
      // Like the controller: Done starts the wait for the backend's last word,
      // and that word, when it comes, is what ends the run.
      voice.publish = (text, isFinal) => {
        options.onTranscript(text, isFinal);
        if (isFinal) setState('idle');
      };
      return {
        state,
        mode: 'live',
        levels,
        elapsedMs: voice.elapsedMs,
        error: null,
        start: () => {
          voice.starts += 1;
          setState('listening');
        },
        done: () => setState('finishing'),
        cancel: () => setState('idle'),
        // A live run's words are in the field already: taking it back ends it.
        takeover: () => {
          setState('idle');
          return false;
        },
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

function setup(state: Session['state'] = 'idle') {
  const onSend = vi.fn().mockResolvedValue(undefined);
  render(
    <Composer
      session={{ ...session, state }}
      agent={claudeAgent}
      deviceOnline
      queue={[]}
      sttEnabled
      question={null}
      onSend={onSend}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />,
  );
  return { onSend, field: composerField };
}

const say = (text: string, isFinal = false) => act(() => voice.publish?.(text, isFinal));

/**
 * jsdom has no layout, so the field is handed the measurements a transcript
 * longer than eight lines would produce: `scrollHeight` is the height the text
 * wants, and `scrollTop` a real property rather than jsdom's no-op setter, so
 * where the field was scrolled to can be read back.
 */
function measured(el: HTMLTextAreaElement, scrollHeight: number): HTMLTextAreaElement {
  let top = 0;
  Object.defineProperty(el, 'scrollHeight', { configurable: true, get: () => scrollHeight });
  Object.defineProperty(el, 'scrollTop', {
    configurable: true,
    get: () => top,
    set: (value: number) => {
      top = value;
    },
  });
  return el;
}

const LONG_TRANSCRIPT = Array.from(
  { length: 14 },
  (_, line) => `line ${line + 1} of what was just said`,
).join(' ');

/** What the dictation's own Cancel is called: an edited queued message has another. */
const CANCEL = strings.a11y.choice(strings.common.cancel, strings.compose.dictate);

/** The buttons at the end of the row, in the order the keyboard finds them. */
const endOfRow = (): string[] =>
  [...document.querySelectorAll('.composer-box-trail button')].map(
    (b) => b.getAttribute('aria-label') ?? b.textContent ?? '',
  );

beforeEach(() => {
  agreedToVoice();
  voice.publish = null;
  voice.elapsedMs = 12_000;
  voice.starts = 0;
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('dictation in the composer', () => {
  it('starts listening on the mic button, with no chord to hold', async () => {
    const user = userEvent.setup();
    setup();

    await user.keyboard('{Alt>} {/Alt}');
    expect(document.querySelector('.voice-meter')).toBeNull();

    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    expect(document.querySelector('.voice-meter')).not.toBeNull();
    expect(screen.getByText(strings.voice.transcribing)).toBeInTheDocument();
  });

  it('offers Done in Send\'s place, Cancel beside it, and an elapsed timer while listening', async () => {
    const user = userEvent.setup();
    setup();
    const send = screen.getByRole('button', { name: strings.compose.send });
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    expect(endOfRow()).toEqual([CANCEL, strings.voice.done]);
    expect(screen.getByRole('button', { name: CANCEL })).toHaveTextContent(strings.common.cancel);
    // Done is the round button itself, so nothing in the row takes its place.
    expect(screen.getByRole('button', { name: strings.voice.done })).toBe(send);
    expect(screen.getByLabelText(strings.voice.listeningFor('0:12'))).toHaveTextContent('0:12');
    // The send button and the mic itself are not part of the listening row.
    expect(screen.queryByRole('button', { name: strings.compose.send })).toBeNull();
    expect(screen.queryByRole('button', { name: strings.compose.dictate })).toBeNull();
  });

  it('appends the transcript to the draft the mic was pressed on', async () => {
    const user = userEvent.setup();
    const { field } = setup();
    await user.click(field());
    await user.keyboard('after lunch');
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    say('run the');
    say('run the auth suite');

    expect(field()).toHaveValue('after lunch run the auth suite');
  });

  it('leaves the transcript in the field on Done and sends nothing', async () => {
    const clock = pressClock();
    const user = userEvent.setup();
    const { field, onSend } = setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    say('run the auth suite');

    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    say('run the auth suite on CI', true);

    expect(field()).toHaveValue('run the auth suite on CI');
    expect(onSend).not.toHaveBeenCalled();

    // It is an ordinary draft now: the ordinary Send button is what sends it.
    clock.later();
    await user.click(screen.getByRole('button', { name: strings.compose.send }));
    expect(onSend).toHaveBeenCalledWith('run the auth suite on CI', [], 'auto');
  });

  it('answers the click on Done with a spinner, and offers Send once the words are in', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    say('run the auth suite');

    await user.click(screen.getByRole('button', { name: strings.voice.done }));

    // Only Cancel can be clicked while the transcript is on its way.
    expect(endOfRow()).toEqual([CANCEL, strings.voice.finishing]);
    expect(screen.queryByRole('button', { name: strings.compose.send })).toBeNull();
    const working = screen.getByRole('button', { name: strings.voice.finishing });
    expect(working).toHaveAttribute('aria-busy', 'true');
    expect(working.querySelector('.spinner')).not.toBeNull();
    // The status line says what is being waited for, in the same words.
    expect(screen.getByText(strings.voice.finishing)).toBeInTheDocument();

    say('run the auth suite on CI', true);

    // With no polish the final transcript is what will be sent, so Send is back.
    expect(screen.queryByText(strings.voice.finishing)).toBeNull();
    expect(screen.getByRole('button', { name: strings.compose.send })).toBe(working);
    expect(working).not.toHaveAttribute('aria-busy');
  });

  it('lets a keystroke take the field back from dictation', async () => {
    const user = userEvent.setup();
    const { field } = setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    say('run the auth suite');

    // Focused from the code, the way taking a command row focuses it: that is
    // not a person reaching for the field, so the keystroke is what ends this.
    act(() => field().focus());
    await user.keyboard(' twice');
    say('run the auth suite again');

    expect(field()).toHaveValue('run the auth suite twice');
    expect(document.querySelector('.voice-meter')).toBeNull();
  });

  it('follows the words while dictating, so the newest line stays in view', async () => {
    const user = userEvent.setup();
    const { field } = setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    const el = measured(field() as HTMLTextAreaElement, 600);

    say(LONG_TRANSCRIPT);

    // The field stops growing at its eight lines and scrolls inside, and what
    // it shows is the end of the words: `docs/DESIGN.md` § "The composer".
    expect(el).toHaveValue(LONG_TRANSCRIPT);
    expect(el.style.height).toBe(`${FIELD_MAX_LINES * FIELD_LINE_PX}px`);
    expect(el.scrollTop).toBe(600);
  });

  it('lets a click into the field take it back, so the words can be read back', async () => {
    const user = userEvent.setup();
    const { field } = setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    const el = measured(field() as HTMLTextAreaElement, 600);
    say(LONG_TRANSCRIPT);
    expect(el.scrollTop).toBe(600);

    // Reaching for the field is a takeover, exactly as a keystroke is.
    await user.click(el);

    expect(document.querySelector('.voice-meter')).toBeNull();
    expect(el).toHaveValue(LONG_TRANSCRIPT);

    // Scrolled back to read, the field stays where it was put: a late
    // transcript writes nothing and moves nothing.
    el.scrollTop = 40;
    say(`${LONG_TRANSCRIPT} and one more`);

    expect(el).toHaveValue(LONG_TRANSCRIPT);
    expect(el.scrollTop).toBe(40);
  });

  it('keeps following through the finishing spinner, and lets go once it is over', async () => {
    const user = userEvent.setup();
    const { field } = setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    const el = measured(field() as HTMLTextAreaElement, 600);

    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    say(`${LONG_TRANSCRIPT} and one more`, true);

    expect(el.scrollTop).toBe(600);

    // The words are an ordinary draft now, and where it is read from is the
    // person's business: a typed edit moves nothing.
    el.scrollTop = 120;
    await user.click(el);
    await user.keyboard(' twice');

    expect(el.scrollTop).toBe(120);
  });

  it('leaves a typed draft where it is, because a caret keeps itself in view', async () => {
    const user = userEvent.setup();
    const { field } = setup();
    const el = measured(field() as HTMLTextAreaElement, 600);
    const typed = 'typed draft';

    await user.click(el);
    await user.keyboard(typed);

    expect(el).toHaveValue(typed);
    expect(el.style.height).toBe(`${FIELD_MAX_LINES * FIELD_LINE_PX}px`);
    expect(el.scrollTop).toBe(0);
  });

  it('hides the microphone entirely when the gateway has no speech backend', () => {
    render(
      <Composer
        session={session}
        agent={claudeAgent}
        deviceOnline
        queue={[]}
        sttEnabled={false}
        question={null}
        onSend={vi.fn()}
        onAnswer={vi.fn().mockResolvedValue(undefined)}
        onSetOption={vi.fn()}
        onRemoveQueued={vi.fn()}
        onTakeover={vi.fn()}
        stopping={false}
        onStop={vi.fn()}
      />,
    );
    expect(screen.queryByRole('button', { name: strings.compose.dictate })).toBeNull();
  });
});

/**
 * Cancel leaves nothing of a dictation. It stands where the microphone was, so the
 * second half of a double click must not undo what the first half did.
 */
describe('cancelling a dictation', () => {
  const cancel = () => screen.getByRole('button', { name: CANCEL });
  const mic = () => screen.getByRole('button', { name: strings.compose.dictate });

  it('takes the dictated words out again and keeps what was typed before them', async () => {
    const clock = pressClock();
    const user = userEvent.setup();
    const { field, onSend } = setup();
    await user.click(field());
    await user.keyboard('after lunch');
    await user.click(mic());
    say('run the auth suite');
    expect(field()).toHaveValue('after lunch run the auth suite');

    clock.later();
    await user.click(cancel());

    expect(field()).toHaveValue('after lunch');
    expect(document.querySelector('.voice-meter')).toBeNull();
    expect(document.querySelector('.voice-status')).toBeNull();
    expect(onSend).not.toHaveBeenCalled();
    // A word that was still on its way has nowhere to go.
    say('run the auth suite on CI', true);
    expect(field()).toHaveValue('after lunch');
  });

  it('works while the last words are awaited too', async () => {
    const clock = pressClock();
    const user = userEvent.setup();
    const { field } = setup();
    await user.click(mic());
    say('run the auth suite');
    await user.click(screen.getByRole('button', { name: strings.voice.done }));

    clock.later();
    await user.click(cancel());

    expect(field()).toHaveValue('');
    expect(screen.queryByText(strings.voice.finishing)).toBeNull();
  });

  it('leaves the field alone when something else has written there since', async () => {
    const clock = pressClock();
    const user = userEvent.setup();
    const { field } = setup();
    await user.click(mic());
    say('run the auth suite');
    act(() =>
      useDrafts
        .getState()
        .setText(sessionKey(session.device_id, session.session_id), 'a message handed back'),
    );

    clock.later();
    await user.click(cancel());

    expect(field()).toHaveValue('a message handed back');
  });

  it('counts a double click on the microphone once', async () => {
    const clock = pressClock();
    const user = userEvent.setup();
    setup();

    await user.dblClick(mic());
    expect(voice.starts).toBe(1);
    expect(document.querySelector('.voice-meter')).not.toBeNull();

    clock.later();
    await user.dblClick(cancel());
    expect(voice.starts).toBe(1);
    expect(document.querySelector('.voice-meter')).toBeNull();
  });

  it('keeps the keyboard where it was, beside a turn that can be stopped too', async () => {
    const clock = pressClock();
    const user = userEvent.setup();
    const { field } = setup('running');
    await user.type(field(), 'and lint');
    act(() => mic().focus());

    await user.keyboard('{Enter}');
    expect(cancel()).toHaveFocus();

    clock.later();
    await user.keyboard('{Enter}');
    expect(mic()).toHaveFocus();
  });
});

/**
 * A turn that is under way can be stopped whatever the round button is doing: while
 * it is Done or a spinner, Stop is in the menu beside it.
 */
describe('stopping the turn while dictating', () => {
  it('keeps Stop two presses away', async () => {
    const user = userEvent.setup();
    setup('running');
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    expect(endOfRow()).toEqual([CANCEL, strings.compose.more, strings.voice.done]);
    await user.click(screen.getByRole('button', { name: strings.compose.more }));
    expect(screen.getByRole('button', { name: strings.compose.stop })).toBeEnabled();
    // Half a sentence is nothing to interrupt a turn with.
    expect(screen.queryByRole('button', { name: strings.compose.now })).toBeNull();
  });
});

/**
 * A57 — the listening row: a waveform that fills the row, the elapsed timer
 * right after it and Done in Send's slot. At Done the waveform rests and the
 * timer gives way to "Transcribing…" beside the spinner; once the words are in
 * the ordinary row takes its place in one step, with the status line.
 */
describe('the listening row', () => {
  const row = () => document.querySelector<HTMLElement>('.voice-meter');

  it('draws the waveform as decoration, with the timer after it', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    expect(row()).toHaveAttribute('data-phase', 'listening');
    expect(row()?.querySelector('canvas')).toHaveAttribute('aria-hidden', 'true');
    const timer = screen.getByLabelText(strings.voice.listeningFor('0:12'));
    expect(timer).not.toHaveAttribute('aria-hidden');
    // "Transcribing…" waits, unseen, for Done.
    expect(screen.getByText(strings.voice.rowTranscribing)).toHaveAttribute('aria-hidden', 'true');
  });

  it('reads m:ss and stops at 59:59', async () => {
    voice.elapsedMs = 2 * 3_600_000;
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    expect(screen.getByLabelText(strings.voice.listeningFor('59:59'))).toHaveTextContent('59:59');
  });

  it('rests at Done, the timer giving way to Transcribing… beside the spinner', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    await user.click(screen.getByRole('button', { name: strings.voice.done }));

    expect(row()).toHaveAttribute('data-phase', 'resting');
    expect(screen.getByText(strings.voice.rowTranscribing)).not.toHaveAttribute('aria-hidden');
    expect(screen.getByText('0:12')).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getByRole('button', { name: strings.voice.finishing })).toHaveAttribute(
      'aria-busy',
      'true',
    );
  });

  it('gives way to the ordinary row in one step once the words are in', async () => {
    const user = userEvent.setup();
    setup();
    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));
    await user.click(screen.getByRole('button', { name: strings.voice.done }));
    expect(screen.getByText(strings.voice.finishing)).toBeInTheDocument();

    say('run the auth suite', true);

    // The row, the status line and the slot change in the same render.
    expect(row()).toBeNull();
    expect(document.querySelector('.voice-status')).toBeNull();
    expect(screen.getByRole('button', { name: strings.compose.send })).toBeInTheDocument();
  });

  it('appears in one step with its status line', async () => {
    const user = userEvent.setup();
    setup();

    await user.click(screen.getByRole('button', { name: strings.compose.dictate }));

    expect(row()).not.toBeNull();
    expect(document.querySelector('.voice-status')).toHaveTextContent(strings.voice.transcribing);
    // The pickers give the waveform their place.
    expect(document.querySelector('.composer-word')).toBeNull();
  });
});

describe('product name', () => {
  it('reads "SideCode" wherever the user sees it in English', () => {
    expect(strings.productName).toBe('SideCode');
    expect(strings.login.title).toBe('SideCode');
  });
});
