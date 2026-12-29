/**
 * A78 — the files on their way to the mock computers (PROTOCOL §6.3). Nothing of them is kept but how
 * much has come, which is all that the pieces after it and the message that names them ask for.
 */
import type { Attachment } from '../src/protocol/types';

/** A piece takes a moment, so a large file is seen on its way. */
export const PIECE_MS = 120;

const PIECE_BYTES = 512 * 1024;

interface Refusal {
  error: { code: string; message: string };
}

const refuse = (code: string, message: string): Refusal => ({ error: { code, message } });

export interface Piece {
  device_id: string;
  upload_id: string;
  offset: number;
  size: number;
  data: string;
}

export class Uploads {
  private readonly files = new Map<string, { size: number; received: number }>();

  private key = ({ device_id, upload_id }: Pick<Piece, 'device_id' | 'upload_id'>): string =>
    `${device_id}/${upload_id}`;

  /** Takes a piece that begins where the file ends, and says how much of it is there in any case. */
  take(piece: Piece): { received: number } | Refusal {
    const { offset, size, data, upload_id } = piece;
    const length = Buffer.byteLength(data, 'base64');
    if (!/^[0-9a-f]{32}$/.test(upload_id)) return refuse('bad_request', 'upload_id must be 32 hex digits');
    if (length > PIECE_BYTES || offset < 0 || offset + length > size) {
      return refuse('bad_request', 'not a piece of this file');
    }
    const key = this.key(piece);
    const file = this.files.get(key) ?? { size, received: 0 };
    if (file.size !== size) return refuse('conflict', 'the file has another size');
    if (offset === file.received) file.received += length;
    this.files.set(key, file);
    return { received: file.received };
  }

  cancel(piece: Pick<Piece, 'device_id' | 'upload_id'>): void {
    this.files.delete(this.key(piece));
  }

  /** The files a message names go with it, all of them or none (null): one is not whole, or not there. */
  claim(deviceId: string, attachments: unknown): Attachment[] | null {
    if (!Array.isArray(attachments)) return [];
    const files: Attachment[] = [];
    const keys: string[] = [];
    for (const { name, mime, data_base64 = '', upload_id } of attachments as Record<string, string>[]) {
      const said = { name: name ?? '', mime: mime ?? '' };
      if (upload_id === undefined) {
        files.push({ ...said, size: Buffer.byteLength(data_base64, 'base64') });
        continue;
      }
      const key = this.key({ device_id: deviceId, upload_id });
      const file = this.files.get(key);
      if (!file || file.received < file.size) return null;
      files.push({ ...said, size: file.size });
      keys.push(key);
    }
    for (const key of keys) this.files.delete(key);
    return files;
  }
}
