import { base64ToBytes } from '../../../lib/base64';
import { rpc } from '../../../lib/gateway';
import { RequestError } from '../../../lib/ws';
import type { FilePiece } from '../../../protocol/frames';

/** So much of a text is read at once; the person comes to the end of it first, and then to more. */
export const STRETCH = 1024 * 1024;
/** So far into a text a line that was named is looked for. */
const REACH = 32 * STRETCH;
const LINE_FEED = 0x0a;

/** A file of the session's computer, or as much of it as is here. */
export interface ReadFile {
  /** Where the computer found it. */
  path: string;
  kind: FilePiece['kind'];
  mime: string;
  bytes: Uint8Array<ArrayBuffer>;
  /** Where a text goes on after what is here. */
  next: number | null;
}

interface Asked {
  sessionId: string;
  signal: AbortSignal;
}

/**
 * A77: asks for the pieces one after another, so that a long file holds up nothing else on the
 * socket. An image is read whole, and `onProgress` hears how many hundredths of it are here; a text
 * from its beginning past the line that was named.
 */
export async function readFile(
  asked: Asked,
  path: string,
  line: number | null,
  onProgress: (hundredths: number) => void,
): Promise<ReadFile> {
  const first = await piece(asked, { path });
  if (first.kind === 'text') return readText(asked, begun(first), line);
  if (first.kind === 'other') return begun(first);
  try {
    return await readImage(asked, first, onProgress);
  } catch (error) {
    // It was written meanwhile: once more from its beginning.
    if (!(error instanceof RequestError) || error.code !== 'conflict') throw error;
    return readImage(asked, await piece(asked, { path: first.path }), onProgress);
  }
}

/** The text with the next stretch of it. */
export const readOn = (asked: Asked, file: ReadFile): Promise<ReadFile> =>
  readTo(asked, file, file.bytes.length + STRETCH);

/** The text until so much of it is here. A log may be written on meanwhile, which is no harm. */
async function readTo(asked: Asked, file: ReadFile, length: number): Promise<ReadFile> {
  const pieces = [file.bytes];
  let next = file.next;
  for (let here = file.bytes.length; next !== null && here < length; ) {
    // By its full path: the end of a path can come to mean another file.
    const more = await piece(asked, { path: file.path, offset: next });
    const bytes = base64ToBytes(more.data ?? '');
    pieces.push(bytes);
    here += bytes.length;
    next = more.next ?? null;
  }
  return { ...file, bytes: joined(pieces), next };
}

async function readText(asked: Asked, start: ReadFile, line: number | null): Promise<ReadFile> {
  let file = await readTo(asked, start, STRETCH);
  while (line !== null && file.next !== null && file.bytes.length < REACH && linesIn(file.bytes) < line) {
    file = await readOn(asked, file);
  }
  return file;
}

async function readImage(asked: Asked, first: FilePiece, onProgress: (hundredths: number) => void): Promise<ReadFile> {
  const pieces = [base64ToBytes(first.data ?? '')];
  let next = first.next ?? null;
  while (next !== null) {
    onProgress(Math.min(99, Math.floor((next / first.size) * 100)));
    const more = await piece(asked, { path: first.path, offset: next, modified: first.modified });
    pieces.push(base64ToBytes(more.data ?? ''));
    next = more.next ?? null;
  }
  return { ...begun(first), bytes: joined(pieces), next };
}

async function piece(
  { sessionId, signal }: Asked,
  of: { path: string; offset?: number; modified?: number },
): Promise<FilePiece> {
  signal.throwIfAborted();
  const read = await rpc('session.file', { session_id: sessionId, ...of });
  signal.throwIfAborted();
  return read;
}

const begun = (first: FilePiece): ReadFile => ({
  path: first.path,
  kind: first.kind,
  mime: first.mime ?? '',
  bytes: base64ToBytes(first.data ?? ''),
  next: first.next ?? null,
});

function linesIn(bytes: Uint8Array): number {
  let lines = 0;
  for (let at = bytes.indexOf(LINE_FEED); at >= 0; at = bytes.indexOf(LINE_FEED, at + 1)) lines += 1;
  return lines;
}

function joined(pieces: readonly Uint8Array<ArrayBuffer>[]): Uint8Array<ArrayBuffer> {
  const [only] = pieces;
  if (pieces.length === 1 && only) return only;
  const whole = new Uint8Array(pieces.reduce((length, piece) => length + piece.length, 0));
  let at = 0;
  for (const piece of pieces) {
    whole.set(piece, at);
    at += piece.length;
  }
  return whole;
}
