/**
 * Stop, as the conversation's page holds it for the round button: it says "Stopping" from the press
 * to the end of the turn, not only until the device has answered, and lets go wherever that end can
 * no longer be waited for.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { OUTLIVED_MS, useStopTurn } from '../src/features/chat/useStopTurn';
import { RequestError } from '../src/lib/ws';
import { useChat } from '../src/stores/chat';
import { keyOf } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { sessions } from '../mock/fixtures';
import type { Session } from '../src/protocol/types';

const running: Session = {
  ...sessions[0]!,
  state: 'running',
  turn: { turn_id: 'trn-1', started_at: 1 },
};
const next: Session = { ...running, turn: { turn_id: 'trn-2', started_at: 2 } };
const over: Session = { ...running, state: 'idle', turn: null };
const other: Session = { ...running, session_id: 'ses-other' };

const nativeStop = useChat.getState().stop;
/** The device's answer to the stop that is out. */
let answer: { take: () => Promise<void>; refuse: (error: Error) => Promise<void> };
const asked = vi.fn(
  (_key: string) =>
    new Promise<void>((resolve, reject) => {
      answer = {
        take: () => act(async () => resolve()),
        refuse: (error) => act(async () => reject(error)),
      };
    }),
);

function page(session: Session = running) {
  const say = vi.fn();
  const view = renderHook(
    (props: { session: Session; live: boolean }) =>
      useStopTurn(keyOf(props.session), props.session, props.live, say),
    { initialProps: { session, live: true } },
  );
  return {
    say,
    stopping: () => view.result.current.stopping,
    press: () => act(() => view.result.current.stop()),
    now: (props: { session?: Session; live?: boolean }) =>
      view.rerender({ session: props.session ?? running, live: props.live ?? true }),
  };
}

beforeEach(() => {
  asked.mockClear();
  useChat.setState({ stop: asked });
});

afterEach(() => {
  vi.useRealTimers();
  useChat.setState({ stop: nativeStop });
});

describe('a stop the device takes', () => {
  it('holds from the press to the end of the turn', async () => {
    const it = page();
    expect(it.stopping()).toBe(false);

    it.press();
    expect(asked.mock.calls).toEqual([[keyOf(running)]]);
    expect(it.stopping()).toBe(true);
    await answer.take();
    expect(it.stopping()).toBe(true);

    it.now({ session: over });
    expect(it.stopping()).toBe(false);
  });

  it('holds while the turn it is to end waits for an approval', async () => {
    const it = page();
    it.press();
    it.now({ session: { ...running, state: 'needs_approval' } });

    expect(it.stopping()).toBe(true);
  });

  it('is not one of the turn a queued message starts after it', async () => {
    const it = page();
    it.press();
    await answer.take();

    it.now({ session: next });

    expect(it.stopping()).toBe(false);
  });

  it('holds over the start of a turn that had no name yet', async () => {
    const it = page({ ...running, state: 'starting', turn: null });
    it.press();
    it.now({ session: running });
    expect(it.stopping()).toBe(true);

    it.now({ session: over });
    expect(it.stopping()).toBe(false);
  });

  it('can be pressed again on a turn that outlives it, counted from the answer', async () => {
    vi.useFakeTimers();
    const it = page();
    it.press();
    act(() => void vi.advanceTimersByTime(OUTLIVED_MS * 2));
    expect(it.stopping()).toBe(true);

    await answer.take();
    act(() => void vi.advanceTimersByTime(OUTLIVED_MS - 1));
    expect(it.stopping()).toBe(true);
    act(() => void vi.advanceTimersByTime(1));
    expect(it.stopping()).toBe(false);
  });
});

describe('a stop the device refuses', () => {
  it('lets go at once, and says that it failed where the refusal has no words', async () => {
    const it = page();
    it.press();
    // What went wrong before is over as Stop is pressed.
    expect(it.say.mock.calls).toEqual([[null]]);

    await answer.refuse(new Error());

    expect(it.stopping()).toBe(false);
    expect(it.say).toHaveBeenLastCalledWith(strings.errors.stopFailed);
  });

  it("says an open prompt has to be answered, in the device's words", async () => {
    const it = page({ ...running, control: 'shared', origin: 'terminal' });
    it.press();

    await answer.refuse(new RequestError({ code: 'conflict', message: 'answer the prompt first' }));

    // The canned conflict sentence would send the reader to Take over, which a shared session does
    // not even offer.
    expect(it.say).toHaveBeenLastCalledWith('answer the prompt first');
  });
});

describe('a stop nothing more is heard of', () => {
  it('is let go of for good when the computer goes offline', async () => {
    const it = page();
    it.press();
    it.now({ live: false });
    expect(it.stopping()).toBe(false);

    it.now({ live: true });
    await answer.take();
    expect(it.stopping()).toBe(false);
  });

  it('stays with the conversation it was pressed in, and is over once that is left', async () => {
    const it = page();
    it.press();
    it.now({ session: other });
    expect(it.stopping()).toBe(false);

    it.now({ session: running });
    expect(it.stopping()).toBe(false);
  });
});
