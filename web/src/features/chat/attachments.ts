/** Attachment limits from PROTOCOL-FROZEN.md §5 (`session.send`). */
import { bytes } from '../../lib/format';
import { strings } from '../../strings';
import type { OutgoingAttachment } from '../../protocol/types';

export const MAX_ATTACHMENTS = 8;
export const MAX_ATTACHMENT_BYTES = 6 * 1024 * 1024;
export const MAX_TEXT_BYTES = 64 * 1024;

export function textTooLong(text: string): boolean {
  return new TextEncoder().encode(text).length > MAX_TEXT_BYTES;
}

export interface AttachmentDraft extends OutgoingAttachment {
  size: number;
}

/**
 * A file that is still being read, which takes a while from a network drive or
 * a cloud folder. It has its place among the draft's files already, so it is
 * seen and can be taken out there. This object is the place: what has been read
 * is put where it is found, and nowhere if it is not.
 */
export interface FileToCome extends Omit<AttachmentDraft, 'data_base64'> {
  data_base64: null;
}

/** A file of a draft. */
export type DraftFile = AttachmentDraft | FileToCome;

export const isRead = (file: DraftFile): file is AttachmentDraft => file.data_base64 !== null;

/** The place a file has in a draft until it has been read. */
export const placeOf = (file: File): FileToCome => ({
  name: file.name,
  mime: file.type || 'application/octet-stream',
  size: file.size,
  data_base64: null,
});

/** Why a file is not even read, or null if it is. */
export const tooLarge = (file: File): string | null =>
  file.size > MAX_ATTACHMENT_BYTES
    ? strings.composer.attachTooLarge(file.name, bytes(MAX_ATTACHMENT_BYTES))
    : null;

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
