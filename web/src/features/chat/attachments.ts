/** What a message takes of files (PROTOCOL.md 2.6 and `session.send`). */
import { bytes } from '../../lib/format';
import { requestId } from '../../lib/ids';
import { strings } from '../../strings';
import type { CarriedAttachment } from '../../protocol/types';

/** Of files that travel inside their message, which is all a computer from before A78 takes. */
export const MAX_CARRIED = 8;
export const MAX_CARRIED_BYTES = 6 * 1024 * 1024;
/** Of files that are brought to the computer ahead of their message (A78). They may have any size. */
export const MAX_FILES = 100;
export const MAX_TEXT_BYTES = 64 * 1024;

export function textTooLong(text: string): boolean {
  return new TextEncoder().encode(text).length > MAX_TEXT_BYTES;
}

/** A file that has been read whole, to travel inside its message. */
export interface CarriedFile extends CarriedAttachment {
  size: number;
}

/** A78: a file that stays where it is and is read piece by piece once its message is sent. */
export interface FileAtHand {
  name: string;
  mime: string;
  size: number;
  file: File;
  /** What the computer knows it by, from the first try to send it to the last. */
  upload_id: string;
}

/** A file that a message can be sent with. */
export type AttachmentDraft = CarriedFile | FileAtHand;

/**
 * A file that is still being read, which takes a while from a network drive or
 * a cloud folder. It has its place among the draft's files already, so it is
 * seen and can be taken out there. This object is the place: what has been read
 * is put where it is found, and nowhere if it is not.
 */
export interface FileToCome extends Omit<CarriedFile, 'data_base64'> {
  data_base64: null;
}

/** A file of a draft. */
export type DraftFile = AttachmentDraft | FileToCome;

export const isAtHand = <T extends object>(file: T | FileAtHand): file is FileAtHand => 'file' in file;

export const isRead = (file: DraftFile): file is AttachmentDraft =>
  isAtHand(file) || file.data_base64 !== null;

const described = (file: File) => ({
  name: file.name,
  mime: file.type || 'application/octet-stream',
  size: file.size,
});

/** The place a file has in a draft until it has been read. */
export const placeOf = (file: File): FileToCome => ({ ...described(file), data_base64: null });

export const atHand = (file: File): FileAtHand => ({
  ...described(file),
  file,
  upload_id: requestId().replaceAll('-', ''),
});

/** Why a file cannot travel inside its message, or null if it can. */
export const tooLarge = (file: File): string | null =>
  file.size > MAX_CARRIED_BYTES
    ? strings.compose.attachTooLarge(file.name, bytes(MAX_CARRIED_BYTES))
    : null;

/** Those of `more` that a message still takes beside the files it has. */
export function thatFit<T extends DraftFile>(there: readonly DraftFile[], more: readonly T[]): T[] {
  const fitting: T[] = [];
  let carried = there.filter((file) => !isAtHand(file)).length;
  for (const file of more) {
    if (there.length + fitting.length >= MAX_FILES) break;
    if (!isAtHand(file)) {
      if (carried >= MAX_CARRIED) continue;
      carried += 1;
    }
    fitting.push(file);
  }
  return fitting;
}

/** What is said where some of `more` had no room beside `there`. */
export const tooMany = (there: readonly DraftFile[], more: readonly DraftFile[]): string =>
  strings.compose.attachTooMany([...there, ...more].every(isAtHand) ? MAX_FILES : MAX_CARRIED);

export function toBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error ?? new Error('read failed'));
    reader.onload = () => {
      const result = String(reader.result ?? '');
      const comma = result.indexOf(',');
      resolve(comma === -1 ? result : result.slice(comma + 1));
    };
    reader.readAsDataURL(file);
  });
}
