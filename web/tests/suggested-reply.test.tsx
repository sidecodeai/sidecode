/**
 * A83 — a suggested reply in the composer's empty field (`docs/DESIGN.md` § "The composer",
 * `protocol/PROTOCOL.md` rule 30): when it is asked for, what hides it and brings it back, and what
 * takes it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, createEvent, fireEvent, render, screen } from '@testing-library/react';
import type { ComponentProps } from 'react';
import { claudeAgent } from '../mock/fixtures';
import type { Command, QuestionEvent, QueuedMessage } from '../src/protocol/types';
import { SETTLE_MS } from '../src/features/chat/useSuggestion';
import { useChat } from '../src/stores/chat';
import { useConnection } from '../src/stores/connection';
import { useDrafts } from '../src/stores/drafts';
import { useFront } from '../src/stores/front';
import { usePreferences } from '../src/stores/preferences';
import { signOut } from '../src/stores/signOut';
import { useSuggestions } from '../src/stores/suggestions';
import { addOptimistic, applyEvents } from '../src/stores/timeline';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, KEY, replied, session, typed } from './inputHistoryChat';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const { Composer } = await import('../src/features/chat/Composer');
type Props = ComponentProps<typeof Composer>;

const REPLY = 'Yes, run the full suite and commit it';
const COMMANDS = [{ name: 'compact', description: 'Make room', argument_hint: null }] as unknown as Command[];

/** The answers to the requests that are out, each given when the test says so. */
let answers: { give: (result: unknown) => void; refuse: () => void }[];
let coarse: boolean;
const onSend = vi.fn<(text: string) => Promise<void>>();

const page = (props: Partial<Props>) => (
  <Composer
    session={session}
    agent={claudeAgent}
    deviceOnline
    queue={[]}
    question={null}
    sttEnabled={false}
    commands={COMMANDS}
    onSend={onSend}
    onAnswer={vi.fn().mockResolvedValue(undefined)}
    onSetOption={vi.fn()}
    onRemoveQueued={vi.fn()}
    onTakeover={vi.fn()}
    stopping={false}
    onStop={vi.fn()}
    {...props}
  />
);

function open(props: Partial<Props> = {}) {
  const view = render(page(props));
  return { ...view, show: (next: Partial<Props>) => view.rerender(page(next)) };
}

const settle = (ms = SETTLE_MS) => act(() => vi.advanceTimersByTime(ms));
const answer = (text: string | null = REPLY, reason: string | null = null) =>
  act(async () => answers.shift()?.give({ text, reason }));
/** Opens the conversation, which is asked for, and answers. */
async function openWith(text: string, props: Partial<Props> = {}) {
  const view = open(props);
  settle();
  await answer(text);
  return view;
}

const shown = () => document.querySelector('.suggestion-words')?.textContent ?? null;
const write = (text: string) => fireEvent.change(field(), { target: { value: text } });
const inFront = (key: string | null) => act(() => useFront.setState({ key }));

/** Presses the key and says whether the field took it from the browser. */
function press(key: string, held: KeyboardEventInit = {}): boolean {
  const event = createEvent.keyDown(field(), { key, ...held });
  fireEvent(field(), event);
  return event.defaultPrevented;
}

/** The transcript goes on by one event, which leaves the session as it is. */
const goesOn = (seq: number) =>
  act(() =>
    useChat.setState((s) => {
      const chat = s.sessions[KEY]!;
      return { sessions: { [KEY]: { ...chat, timeline: applyEvents(chat.timeline, [replied(seq)]) } } };
    }),
  );

beforeEach(() => {
  vi.useFakeTimers();
  answers = [];
  coarse = false;
  onSend.mockReset().mockResolvedValue(undefined);
  rpcMock.mockReset();
  rpcMock.mockImplementation(
    () => new Promise((give, refuse) => answers.push({ give, refuse: () => refuse(new Error('model_failed')) })),
  );
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: coarse && query === '(pointer: coarse)',
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  useDrafts.getState().reset();
  useSuggestions.getState().reset();
  useConnection.setState({ suggestions: { enabled: true } });
  usePreferences.setState({ preferences: { resume_after_limit: false, suggestions: true } });
  useFront.setState({ key: KEY });
  hold([typed(1, 'fix the flaky test'), replied(2)]);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useConnection.setState({ suggestions: null });
  usePreferences.setState({ preferences: undefined });
  useFront.setState({ key: null });
});

describe('asking for a suggestion', () => {
  it('waits until the conversation has waited a moment, and stands in the placeholder’s place', async () => {
    open();
    expect(field().placeholder).toBe(strings.compose.ask('Claude Code'));
    settle(SETTLE_MS - 1);
    expect(rpcMock).not.toHaveBeenCalled();
    settle(1);
    expect(rpcMock.mock.calls).toEqual([['suggestion.get', { session_id: session.session_id }]]);
    expect(shown()).toBeNull();

    await answer();
    expect(shown()).toBe(REPLY);
    expect(field()).toHaveValue('');
    expect(field().placeholder).toBe('');
    expect(field()).toHaveAccessibleName(strings.compose.ask('Claude Code'));
    expect(field()).toHaveAccessibleDescription(strings.compose.suggested(REPLY));
  });

  it('happens once for a state of the transcript that was answered, without words too, and again once it goes on', async () => {
    const { unmount } = open();
    settle();
    await answer(null, 'none');
    expect(shown()).toBeNull();
    expect(field().placeholder).toBe(strings.compose.ask('Claude Code'));

    write('a');
    write('');
    settle();
    unmount();
    open();
    settle();
    expect(rpcMock).toHaveBeenCalledTimes(1);

    goesOn(3);
    settle();
    expect(rpcMock).toHaveBeenCalledTimes(2);
  });

  it('says nothing of a failure, and asks again only when the conversation comes to wait again', async () => {
    open();
    settle();
    await act(async () => answers.shift()?.refuse());
    settle();
    expect(rpcMock).toHaveBeenCalledTimes(1);
    expect(shown()).toBeNull();
    expect(field().placeholder).toBe(strings.compose.ask('Claude Code'));

    inFront(null);
    inFront(KEY);
    settle();
    await answer();
    expect(shown()).toBe(REPLY);
  });

  it('begins its wait again with every event, and never leaves a page that is not in front', () => {
    open();
    settle(SETTLE_MS - 1);
    goesOn(3);
    settle(SETTLE_MS - 1);
    expect(rpcMock).not.toHaveBeenCalled();
    inFront(null);
    settle();
    expect(rpcMock).not.toHaveBeenCalled();
    inFront(KEY);
    settle();
    expect(rpcMock).toHaveBeenCalledTimes(1);
  });

  it.each<[string, () => void]>([
    ['a gateway that has no model for them', () => useConnection.setState({ suggestions: { enabled: false } })],
    ['a gateway too old to suggest any', () => useConnection.setState({ suggestions: null })],
    [
      'an account that has them off',
      () => usePreferences.setState({ preferences: { resume_after_limit: false, suggestions: false } }),
    ],
    ['an account that never chose', () => usePreferences.setState({ preferences: { resume_after_limit: false } })],
    ['a conversation without a word', () => hold([])],
    ['a transcript that is still being read', () => hold([replied(2)], { historyLoaded: false })],
    ['a transcript with a hole', () => hold([replied(2)], { repairing: true })],
    ['a conversation that is not subscribed', () => hold([replied(2)], { subscription: 'pending' })],
  ])('is left out for %s', (_, given) => {
    given();
    open();
    settle();
    expect(rpcMock).not.toHaveBeenCalled();
  });

  it.each<[string, Partial<Props>]>([
    ['a turn runs', { session: { ...session, state: 'running' } }],
    ['a decision waits', { session: { ...session, state: 'needs_approval' } }],
    ['the terminal has the session', { session: { ...session, control: 'terminal' } }],
    ['the computer is offline', { deviceOnline: false }],
    ['a message is queued', { queue: [{ id: 'q1', text: 'next', ts: 1 }] satisfies QueuedMessage[] }],
    ['a question waits', { question: { request_id: 'r1', questions: [] } as unknown as QuestionEvent }],
  ])('is left out while %s, and comes once that is over', (_, props) => {
    const { show } = open(props);
    settle();
    expect(rpcMock).not.toHaveBeenCalled();
    show({});
    settle();
    expect(rpcMock).toHaveBeenCalledTimes(1);
  });

  it('lets an answer go that comes once the person writes, and asks again when the field is empty again', async () => {
    open();
    settle();
    write('no');
    await answer();
    write('');
    expect(shown()).toBeNull();
    settle();
    await answer('Yes, do');
    expect(shown()).toBe('Yes, do');
  });

  it('lets an answer go that was made for an earlier state of the transcript', async () => {
    open();
    settle();
    goesOn(3);
    await answer();
    expect(shown()).toBeNull();
    settle();
    await answer('Yes, do');
    expect(shown()).toBe('Yes, do');
  });

  it('lets an answer go that comes after the conversation was left', async () => {
    const { unmount } = open();
    settle();
    unmount();
    await answer();
    open();
    expect(shown()).toBeNull();
  });
});

describe('a suggestion in the field', () => {
  it('goes with the first letter, and is back when the field is empty again', async () => {
    await openWith(REPLY);
    write('n');
    expect(shown()).toBeNull();
    expect(field()).not.toHaveAttribute('aria-describedby');
    write('');
    expect(shown()).toBe(REPLY);
    expect(rpcMock).toHaveBeenCalledTimes(1);
  });

  it('makes room for an input from the history, and for a file', async () => {
    await openWith(REPLY);
    press('ArrowUp');
    expect(field()).toHaveValue('fix the flaky test');
    expect(shown()).toBeNull();
    press('ArrowDown');
    expect(shown()).toBe(REPLY);

    act(() => useDrafts.getState().addAttachments(KEY, [{ name: 'a.txt', mime: 'text/plain', data: 'YQ==' }] as never));
    expect(shown()).toBeNull();
  });

  it('stays while the page is behind another window, and across the conversation being left', async () => {
    const { unmount } = await openWith(REPLY);
    inFront(null);
    expect(shown()).toBe(REPLY);
    unmount();
    open();
    expect(shown()).toBe(REPLY);
    expect(rpcMock).toHaveBeenCalledTimes(1);
  });

  it('is gone as soon as a message is on its way, and when the transcript goes on', async () => {
    await openWith(REPLY);
    const sends = (sent: boolean) =>
      act(() =>
        useChat.setState((s) => {
          const chat = s.sessions[KEY]!;
          const timeline = sent
            ? addOptimistic(chat.timeline, { id: 'm9', text: 'no', attachments: [], at: 1 })
            : { ...chat.timeline, optimistic: [] };
          return { sessions: { [KEY]: { ...chat, timeline } } };
        }),
      );
    sends(true);
    expect(shown()).toBeNull();
    sends(false);
    expect(shown()).toBe(REPLY);
    goesOn(3);
    expect(shown()).toBeNull();
  });

  it('is never sent by itself: Send is off, and Enter sends nothing', async () => {
    await openWith(REPLY);
    expect(screen.getByRole('button', { name: strings.compose.send })).toBeDisabled();
    press('Enter');
    settle();
    expect(onSend).not.toHaveBeenCalled();
    expect(shown()).toBe(REPLY);
  });

  it('goes with the account', async () => {
    await openWith(REPLY);
    act(() => signOut());
    expect(useSuggestions.getState().suggestions).toEqual({});
  });
});

describe('taking a suggestion', () => {
  it.each(['Tab', 'ArrowRight'])('%s writes it into the field with the caret behind it', async (key) => {
    await openWith(REPLY);
    act(() => field().focus());
    expect(press(key)).toBe(true);

    expect(field()).toHaveValue(REPLY);
    expect(field()).toHaveFocus();
    expect(field().selectionStart).toBe(REPLY.length);
    expect(shown()).toBeNull();
    expect(screen.getByRole('button', { name: strings.compose.send })).toBeEnabled();
    expect(onSend).not.toHaveBeenCalled();
    // The words are the person's from here on, and so is the key.
    expect(press(key)).toBe(false);
  });

  it.each<[string, string, KeyboardEventInit]>([
    ['Shift+Tab', 'Tab', { shiftKey: true }],
    ['Alt+Right', 'ArrowRight', { altKey: true }],
    ['Command+Right', 'ArrowRight', { metaKey: true }],
    ['a Tab that is still held', 'Tab', { repeat: true }],
    ['Left', 'ArrowLeft', {}],
  ])('%s leaves it where it is', async (_, key, held) => {
    await openWith(REPLY);
    expect(press(key, held)).toBe(false);
    expect(shown()).toBe(REPLY);
    expect(field()).toHaveValue('');
  });

  it('leaves Tab to an input method that writes', async () => {
    await openWith(REPLY);
    fireEvent.compositionStart(field());
    expect(press('Tab')).toBe(false);
    expect(field()).toHaveValue('');
  });

  it('leaves Tab to the open list of commands', async () => {
    await openWith(REPLY);
    write('/com');
    act(() => void press('Tab'));
    expect(field()).toHaveValue('/compact');
  });

  it('leaves the keys alone where nothing is suggested', () => {
    open();
    expect(press('Tab')).toBe(false);
    expect(press('ArrowRight')).toBe(false);
  });

  it('shows the key on a computer, and a button on a touch screen', async () => {
    const { unmount } = await openWith(REPLY);
    expect(document.querySelector('kbd.suggestion-key')).toHaveTextContent('Tab');
    expect(screen.queryByRole('button', { name: strings.compose.useSuggestion })).toBeNull();
    unmount();

    coarse = true;
    open();
    expect(document.querySelector('kbd.suggestion-key')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: strings.compose.useSuggestion }));
    expect(field()).toHaveValue(REPLY);
    expect(field()).toHaveFocus();
    expect(field().selectionStart).toBe(REPLY.length);
  });
});
