/**
 * Microphone capture. Prefers an AudioWorklet and falls back to a
 * ScriptProcessor where worklets are unavailable (older Safari, insecure
 * contexts). Emits 16 kHz PCM16LE frames plus each block's level: its peak,
 * which a segment cut waits on, and its energy, which the waveform draws.
 */
import { PcmChunker, energyOf, peakLevel } from './downsample';

export type RecorderError = 'denied' | 'unsupported' | 'failed';

interface Handlers {
  onFrame: (frame: ArrayBuffer) => void;
  onLevel: (peak: number, energy: number, samples: number) => void;
  onError: (error: RecorderError) => void;
}

/**
 * A page cannot silence other tabs or programs, so the browser is asked to take whatever the
 * computer plays out of what the microphone hears: a song's words must not end up in the
 * transcript. `'all'` asks for exactly that, where `true` leaves the extent to the browser. One
 * that knows only `true` and `false` reads the string as `true`.
 */
const MIC_CONSTRAINTS: MediaTrackConstraints = {
  channelCount: 1,
  // TypeScript's DOM types know the constraint as a boolean only.
  echoCancellation: 'all' as unknown as boolean,
  noiseSuppression: true,
};

interface WithWebkit {
  webkitAudioContext?: typeof AudioContext;
}

/**
 * One recording. Opening it takes the person's answer, the browser's audio and a file of code, and
 * it can be stopped during any of them: what arrives after that is let go of at once, and nothing
 * more is reported.
 */
export class MicRecorder {
  private context: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private worklet: AudioWorkletNode | null = null;
  private processor: ScriptProcessorNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private chunker: PcmChunker | null = null;
  private stopped = false;

  constructor(private readonly handlers: Handlers) {}

  /** Whether it is recording now. False is a failure, which was reported, or a stop meanwhile. */
  async start(): Promise<boolean> {
    const AudioCtor =
      globalThis.AudioContext ?? (globalThis as unknown as WithWebkit).webkitAudioContext;
    if (!navigator.mediaDevices?.getUserMedia || !AudioCtor) {
      this.handlers.onError('unsupported');
      return false;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS });
    } catch (err) {
      const name = (err as { name?: string }).name;
      this.fail(name === 'NotAllowedError' || name === 'SecurityError' ? 'denied' : 'failed');
      return false;
    }
    if (this.stopped) {
      stream.getTracks().forEach((track) => track.stop());
      return false;
    }
    this.stream = stream;
    try {
      const context = new AudioCtor();
      this.context = context;
      await context.resume();
      if (this.stopped) return false;
      this.chunker = new PcmChunker(context.sampleRate);
      this.source = context.createMediaStreamSource(stream);
      const usedWorklet = await this.attachWorklet();
      if (this.stopped) return false;
      if (!usedWorklet) this.attachScriptProcessor();
      return true;
    } catch {
      this.fail('failed');
      await this.stop();
      return false;
    }
  }

  async stop(): Promise<void> {
    this.stopped = true;
    const tail = this.chunker?.flush();
    if (tail) this.handlers.onFrame(tail);
    this.worklet?.port.close();
    this.worklet?.disconnect();
    this.processor?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach((track) => track.stop());
    const context = this.context;
    this.worklet = null;
    this.processor = null;
    this.source = null;
    this.stream = null;
    this.context = null;
    this.chunker = null;
    // Forgotten before it is closed: whoever is told of a failure stops the recorder as well, and a
    // context that is already closing refuses to be closed again.
    if (context && context.state !== 'closed') await context.close();
  }

  private fail(error: RecorderError): void {
    if (!this.stopped) this.handlers.onError(error);
  }

  private async attachWorklet(): Promise<boolean> {
    const context = this.context;
    if (!context?.audioWorklet || !this.source) return false;
    try {
      await context.audioWorklet.addModule('/audio-worklet.js');
      if (this.stopped) return false;
      const node = new AudioWorkletNode(context, 'rc-capture');
      node.port.onmessage = (event: MessageEvent<Float32Array>) => this.consume(event.data);
      this.source.connect(node);
      this.worklet = node;
      return true;
    } catch {
      return false;
    }
  }

  private attachScriptProcessor(): void {
    const context = this.context;
    if (!context || !this.source) return;
    // About 43 ms at 48 kHz: the waveform wants a level in every 80 ms window.
    const node = context.createScriptProcessor(2048, 1, 1);
    node.onaudioprocess = (event) => this.consume(event.inputBuffer.getChannelData(0));
    this.source.connect(node);
    // A ScriptProcessor only runs while connected to the graph; a muted gain
    // node keeps it alive without playing the microphone back to the user.
    const mute = context.createGain();
    mute.gain.value = 0;
    node.connect(mute);
    mute.connect(context.destination);
    this.processor = node;
  }

  private consume(block: Float32Array): void {
    if (!this.chunker) return;
    this.handlers.onLevel(peakLevel(block), energyOf(block), block.length);
    for (const frame of this.chunker.push(block)) this.handlers.onFrame(frame);
  }
}
