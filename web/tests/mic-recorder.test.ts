/**
 * The dictation recorder: what it asks of the microphone; where a browser has no
 * AudioWorklet, a ScriptProcessor in 2048-frame blocks, about 43 ms at 48 kHz, so
 * the waveform hears a level in every 80 ms window; and that a dictation taken back
 * while it is still opening leaves no microphone behind.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MicRecorder } from '../src/features/voice/recorder';

const blockSizes: number[] = [];

class NoWorkletAudioContext {
  sampleRate = 48_000;
  state = 'running';
  destination = {};
  resume = () => Promise.resolve();
  close = () => Promise.resolve();
  createMediaStreamSource = () => ({ connect: () => undefined, disconnect: () => undefined });
  createScriptProcessor = (size: number) => {
    blockSizes.push(size);
    return { connect: () => undefined, disconnect: () => undefined, onaudioprocess: null };
  };
  createGain = () => ({ gain: { value: 1 }, connect: () => undefined });
}

beforeEach(() => {
  blockSizes.length = 0;
  vi.stubGlobal('AudioContext', NoWorkletAudioContext);
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia: async () => ({ getTracks: () => [] }) },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, 'mediaDevices');
});

it('asks the browser to keep what the computer plays out of the recording', async () => {
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [] }));
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } });
  const recorder = new MicRecorder({
    onFrame: () => undefined,
    onLevel: () => undefined,
    onError: () => undefined,
  });

  expect(await recorder.start()).toBe(true);
  expect(getUserMedia).toHaveBeenCalledExactlyOnceWith({
    audio: { channelCount: 1, echoCancellation: 'all', noiseSuppression: true },
  });
  await recorder.stop();
});

describe('the recorder without an AudioWorklet', () => {
  it('takes the microphone in 2048-frame blocks', async () => {
    const recorder = new MicRecorder({
      onFrame: () => undefined,
      onLevel: () => undefined,
      onError: () => undefined,
    });

    expect(await recorder.start()).toBe(true);
    expect(blockSizes).toEqual([2048]);
    await recorder.stop();
  });
});

/** The waits of an opening, in order: the person's answer, the audio, the worklet's code. */
const STEPS = ['permission', 'audio', 'worklet'] as const;
type Step = (typeof STEPS)[number];

/** A browser that stands still at one of them until it is told to go on. */
function slowBrowser(slow: Step) {
  let goOn: () => void = () => undefined;
  let refuse: (reason: unknown) => void = () => undefined;
  let arrive: () => void = () => undefined;
  const arrived = new Promise<void>((resolve) => (arrive = resolve));
  const wait = new Promise<void>((resolve, reject) => {
    goOn = resolve;
    refuse = reject;
  });
  const at = (step: Step): Promise<void> => {
    if (step !== slow) return Promise.resolve();
    arrive();
    return wait;
  };

  const track = { stop: vi.fn() };
  const contexts: { state: string }[] = [];
  const taps: string[] = [];
  class SlowAudioContext extends NoWorkletAudioContext {
    audioWorklet = { addModule: () => at('worklet') };
    constructor() {
      super();
      contexts.push(this);
    }
    override resume = () => at('audio');
    override close = async () => {
      if (this.state === 'closed') throw new DOMException('closed already', 'InvalidStateError');
      this.state = 'closed';
    };
    override createScriptProcessor = () => {
      taps.push('processor');
      return { connect: () => undefined, disconnect: () => undefined, onaudioprocess: null };
    };
  }
  vi.stubGlobal('AudioContext', SlowAudioContext);
  vi.stubGlobal(
    'AudioWorkletNode',
    class {
      port = { onmessage: null, close: () => undefined };
      connect = () => undefined;
      disconnect = () => undefined;
      constructor() {
        taps.push('worklet');
      }
    },
  );
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: {
      getUserMedia: async () => {
        await at('permission');
        return { getTracks: () => [track] };
      },
    },
  });
  return { arrived, goOn: () => goOn(), refuse: (reason: unknown) => refuse(reason), track, contexts, taps };
}

describe('a recorder stopped while it is still opening', () => {
  const heard = { onFrame: vi.fn(), onLevel: vi.fn(), onError: vi.fn() };

  beforeEach(() => {
    for (const handler of Object.values(heard)) handler.mockReset();
  });

  /** Starts, stops at the slow step, then lets the browser go on. */
  async function stoppedAt(step: Step, then: 'go on' | 'refuse' = 'go on') {
    const browser = slowBrowser(step);
    const recorder = new MicRecorder(heard);
    const started = recorder.start();
    await browser.arrived;
    await recorder.stop();
    if (then === 'refuse') browser.refuse(new DOMException('no', 'NotAllowedError'));
    else browser.goOn();
    return { ...browser, started: await started };
  }

  it.each(STEPS)('lets go of the microphone and the audio, and hears nothing: %s', async (step) => {
    const { started, track, contexts, taps } = await stoppedAt(step);

    expect(started).toBe(false);
    expect(track.stop).toHaveBeenCalled();
    expect(contexts.every(({ state }) => state === 'closed')).toBe(true);
    expect(taps).toEqual([]);
    expect(heard.onFrame).not.toHaveBeenCalled();
    expect(heard.onError).not.toHaveBeenCalled();
  });

  it('opens no audio for a microphone it does not keep', async () => {
    expect((await stoppedAt('permission')).contexts).toEqual([]);
  });

  it.each(STEPS)('says nothing of a browser that then refuses: %s', async (step) => {
    const { started } = await stoppedAt(step, 'refuse');

    expect(started).toBe(false);
    expect(heard.onError).not.toHaveBeenCalled();
  });

  it('still says why it could not open while it is wanted, and closes the audio once', async () => {
    const browser = slowBrowser('audio');
    const recorder = new MicRecorder(heard);
    // What the dictation does when it is told of a failure.
    heard.onError.mockImplementation(() => void recorder.stop());
    const started = recorder.start();
    await browser.arrived;
    browser.refuse(new Error('no audio'));

    expect(await started).toBe(false);
    expect(heard.onError).toHaveBeenCalledExactlyOnceWith('failed');
    expect(browser.track.stop).toHaveBeenCalled();
    expect(browser.contexts).toMatchObject([{ state: 'closed' }]);
  });
});
