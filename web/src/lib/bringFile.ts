/**
 * A78: brings one file to a computer in pieces, however large it is.
 *
 * A piece is read from where the file lies when its turn comes, so the page never
 * holds more of it than what is on its way. A connection that goes, a computer
 * that is away for a while and an answer that does not come stop nothing: the
 * computer is asked how much it has, and the rest follows from there.
 */
import { strings } from '../strings';
import { bytesToBase64 } from './base64';
import { rpc } from './gateway';
import { RequestError } from './ws';

const KIB = 1024;
const FIRST_PIECE = 128 * KIB;
const SMALLEST_PIECE = 16 * KIB;
/** The most a piece may hold (PROTOCOL.md 2.6). */
const LARGEST_PIECE = 512 * KIB;
const MOST_AT_ONCE = 8;

/** What is on its way stays within about a second of what the line carries, so nothing else waits behind it. */
const QUICK_MS = 1_000;
const SLOW_MS = 2_000;

const FIRST_WAIT_MS = 500;
const LONGEST_WAIT_MS = 5_000;

export interface Bringing {
  deviceId: string;
  uploadId: string;
  file: File;
  /** Whether some of it may be there already, which is asked before anything is sent. */
  begun: boolean;
  signal: AbortSignal;
  /** How much of it is there now. */
  onProgress: (received: number) => void;
  /** Nothing gets through at the moment; it goes on by itself. */
  onWaiting: () => void;
}

/** How large the pieces are and how many are out at once, by how long their answers take. */
class Pace {
  piece = FIRST_PIECE;
  atOnce = 1;

  answered(ms: number): void {
    if (ms > SLOW_MS) this.slower();
    else if (ms < QUICK_MS) this.faster();
  }

  slower(): void {
    if (this.atOnce > 1) this.atOnce = Math.ceil(this.atOnce / 2);
    else this.piece = Math.max(SMALLEST_PIECE, this.piece / 2);
  }

  private faster(): void {
    if (this.piece < LARGEST_PIECE) this.piece *= 2;
    else this.atOnce = Math.min(MOST_AT_ONCE, this.atOnce + 1);
  }
}

/** The computer has another amount than was sent: a piece was lost, so it is asked. */
class Misplaced extends Error {}

/** What passes by itself. An `internal` without a word is the connection that went (`lib/ws.ts`). */
function passes(error: unknown): boolean {
  if (error instanceof Misplaced) return true;
  if (!(error instanceof RequestError)) return false;
  if (error.code === 'internal') return error.message === '';
  return ['timeout', 'disconnected', 'device_offline'].includes(error.code);
}

async function read(file: File, from: number, length: number): Promise<Uint8Array> {
  try {
    return new Uint8Array(await file.slice(from, from + length).arrayBuffer());
  } catch {
    // It was changed, moved or unplugged since it was picked.
    throw new Error(strings.compose.attachFailed(file.name));
  }
}

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

/** Sends a piece and says how much is there after it. */
async function send(
  { deviceId, uploadId, file, signal }: Bringing,
  offset: number,
  data: Uint8Array,
): Promise<number> {
  signal.throwIfAborted();
  const { received } = await rpc('device.upload', {
    device_id: deviceId,
    upload_id: uploadId,
    offset,
    size: file.size,
    data: bytesToBase64(data),
  });
  signal.throwIfAborted();
  return received;
}

/** An empty piece asks how much is there, and is all there is to send of an empty file. */
const ask = (bringing: Bringing): Promise<number> => send(bringing, 0, new Uint8Array());

/** Sends all that is missing from `start` on. */
async function sendFrom(bringing: Bringing, start: number, pace: Pace): Promise<void> {
  const { file, onProgress } = bringing;
  const out: { end: number; answer: Promise<{ received: number; ms: number }> }[] = [];
  let next = start;
  let there = start;
  while (there < file.size) {
    while (next < file.size && out.length < pace.atOnce) {
      const data = await read(file, next, pace.piece);
      const sentAt = performance.now();
      const answer = send(bringing, next, data).then((received) => ({
        received,
        ms: performance.now() - sentAt,
      }));
      // One that fails is heard of in its turn, or not at all once one before it has failed.
      answer.catch(() => undefined);
      next += data.length;
      out.push({ end: next, answer });
    }
    const { end, answer } = out.shift()!;
    const { received, ms } = await answer;
    if (received !== end) throw new Misplaced();
    there = received;
    pace.answered(ms);
    onProgress(there);
  }
}

/** Resolves once the whole file is on the computer. Rejects with what the computer said against it. */
export async function bringFile(bringing: Bringing): Promise<void> {
  const { file, signal, onProgress, onWaiting } = bringing;
  const pace = new Pace();
  let wait = FIRST_WAIT_MS;
  let asks = bringing.begun || file.size === 0;
  const progressed = (received: number): void => {
    wait = FIRST_WAIT_MS;
    onProgress(received);
  };
  for (;;) {
    try {
      const there = asks ? await ask(bringing) : 0;
      if (asks) progressed(there);
      await sendFrom({ ...bringing, onProgress: progressed }, there, pace);
      return;
    } catch (error) {
      if (!passes(error)) throw error;
      pace.slower();
      onWaiting();
      await sleep(wait);
      signal.throwIfAborted();
      wait = Math.min(LONGEST_WAIT_MS, wait * 2);
      asks = true;
    }
  }
}
