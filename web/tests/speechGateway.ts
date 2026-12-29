/**
 * A gateway's speech sockets and a microphone, for the tests that dictate with the
 * real controller. Every socket the page dials is kept, accepts at once and answers
 * when told; the microphone hears silence and says whether it is open.
 */
import { vi } from 'vitest';

export class SpeechSocket {
  binaryType = '';
  readyState = 0;
  sent: (string | ArrayBuffer)[] = [];
  onopen: ((ev: unknown) => void) | null = null;
  onclose: ((ev: unknown) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;

  constructor(readonly url: string) {
    queueMicrotask(() => {
      this.readyState = 1;
      this.onopen?.({});
    });
  }

  send(data: string | ArrayBuffer): void {
    this.sent.push(data);
  }

  close(): void {
    this.readyState = 3;
  }

  deliver(frame: Record<string, unknown>): void {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }

  said(type: string): boolean {
    return this.sent.some((item) => typeof item === 'string' && item.includes(type));
  }
}

/** Just enough of an audio graph for the recorder's ScriptProcessor path. */
class SilentAudioContext {
  sampleRate = 48_000;
  state = 'running';
  destination = {};
  resume = () => Promise.resolve();
  close = () => Promise.resolve();
  createMediaStreamSource = () => ({ connect: () => undefined, disconnect: () => undefined });
  createScriptProcessor = () => ({
    connect: () => undefined,
    disconnect: () => undefined,
    onaudioprocess: null,
  });
  createGain = () => ({ gain: { value: 1 }, connect: () => undefined });
}

export interface Speech {
  /** Every socket the page dialled, oldest first. */
  dialled: SpeechSocket[];
  /** How often a microphone was asked for, and how many are open now. */
  microphone: { asked: number; open: number };
}

/** Puts both in the browser's place, until `unstubSpeech`. */
export function stubSpeech(): Speech {
  const speech: Speech = { dialled: [], microphone: { asked: 0, open: 0 } };
  const { dialled, microphone } = speech;
  vi.stubGlobal(
    'WebSocket',
    class extends SpeechSocket {
      constructor(url: string) {
        super(url);
        dialled.push(this);
      }
    },
  );
  vi.stubGlobal('AudioContext', SilentAudioContext);
  const getUserMedia = async () => {
    microphone.asked += 1;
    microphone.open += 1;
    return { getTracks: () => [{ stop: () => void (microphone.open -= 1) }] };
  };
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } });
  return speech;
}

export function unstubSpeech(): void {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, 'mediaDevices');
}
