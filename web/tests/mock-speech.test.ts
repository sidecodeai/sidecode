/**
 * What the mock hears in a dictation, by the app's own `useVoice` on a virtual
 * clock: its sockets are the mock's, and only what is between them is made up.
 */
import { EventEmitter } from 'node:events';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { useVoice, type RecorderHandlers } from '../src/features/voice/useVoice';
import type { SttSocketLike } from '../src/features/voice/sttSocket';
import { speech, transcribe, type SpeechSocket } from '../mock/speech';

/** An app's socket that is open at once, with the mock at its other end. */
function dial(url: string, username: string): SttSocketLike {
  const far = new EventEmitter();
  const near: SttSocketLike = {
    binaryType: '',
    readyState: 1,
    send: (data) => void far.emit('message', data, typeof data !== 'string'),
    close: () => {
      if (near.readyState === 3) return;
      near.readyState = 3;
      far.emit('close');
      near.onclose?.({});
    },
    onopen: null,
    onclose: null,
    onerror: null,
    onmessage: null,
  };
  const mock = Object.assign(far, { send: (data: string) => near.onmessage?.({ data }), close: near.close });
  transcribe(mock as unknown as SpeechSocket, {
    username,
    partials: !url.endsWith('partials=0'),
    script: speech,
  });
  void Promise.resolve().then(() => near.onopen?.({}));
  return near;
}

/** Somebody who dictates, and is heard from the first word to the last. */
function speaker(username = 'admin') {
  const held = { sockets: 0, words: '' };
  let mic: RecorderHandlers | null = null;
  const { result } = renderHook(() =>
    useVoice({
      enabled: true,
      onTranscript: (text) => void (held.words = text),
      factory: (url) => {
        held.sockets += 1;
        return dial(url, username);
      },
      recorderFactory: (handlers) => {
        mic = handlers;
        return { start: () => Promise.resolve(true), stop: () => Promise.resolve() };
      },
    }),
  );
  const pass = async (seconds: number): Promise<void> => {
    for (let second = 0; second < seconds; second += 1) {
      mic?.onFrame(new ArrayBuffer(2));
      await act(() => vi.advanceTimersByTimeAsync(1_000));
    }
  };
  return { held, voice: result, pass };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the script of the mock’s dictation', () => {
  it.each(['live', 'batch'] as const)('is said once however long a %s dictation takes', async (mode) => {
    const { held, voice, pass } = speaker();
    act(() => voice.current.start(mode));
    await pass(80);
    expect(voice.current.state).toBe('listening');
    expect(held.sockets).toBe(3);

    act(() => voice.current.done());
    await pass(1);
    expect(voice.current.state).toBe('idle');
    expect(held.words).toBe(speech.final);
  });

  it.each(['done', 'cancel'] as const)('is said again in the next one, after %s', async (over) => {
    const { held, voice, pass } = speaker();
    act(() => voice.current.start('live'));
    await pass(40);
    act(() => voice.current[over]());
    await pass(1);
    held.words = '';

    act(() => voice.current.start('live'));
    await pass(3);
    expect(held.words).toBe(speech.partials[0]);
    act(() => voice.current.cancel());
  });

  it('is said to everybody who speaks', async () => {
    const [admin, bob] = [speaker('admin'), speaker('bob')];
    act(() => admin.voice.current.start('live'));
    await admin.pass(1);
    act(() => bob.voice.current.start('live'));
    await bob.pass(3);

    expect(bob.held.words).toBe(speech.partials[0]);
    act(() => admin.voice.current.cancel());
    act(() => bob.voice.current.cancel());
  });
});
