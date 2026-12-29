/**
 * A78: the files that are on their way to a computer ahead of the message that names them, by the id of
 * that message. The conversation's row reads how far they are from here, and Cancel there ends them.
 */
import { create } from 'zustand';
import { isAtHand, type FileAtHand } from '../features/chat/attachments';
import { bringFile } from '../lib/bringFile';
import { NotBrought, errorText } from '../lib/errors';
import { rpc } from '../lib/gateway';
import { RequestError } from '../lib/ws';
import { strings } from '../strings';

export interface Upload {
  /** How much of all the files of the message is on the computer. */
  received: number;
  size: number;
  /** Nothing gets through at the moment; it goes on by itself. */
  waiting: boolean;
}

interface UploadsState {
  uploads: Record<string, Upload>;
  /** The person takes the message back. */
  cancel: (messageId: string) => void;
  /** Sign-out: what is still on its way belongs to an account that has left. */
  reset: () => void;
}

/** Neither is state: nothing draws from them. */
const running = new Map<string, AbortController>();
/** The files of which a computer may have something, by the id each has there. */
const begun = new Set<string>();

export const useUploads = create<UploadsState>((set) => ({
  uploads: {},
  cancel: (messageId) => running.get(messageId)?.abort(),
  reset: () => {
    for (const controller of running.values()) controller.abort();
    running.clear();
    begun.clear();
    set({ uploads: {} });
  },
}));

function note(messageId: string, upload: Upload | null): void {
  useUploads.setState(({ uploads }) => {
    const others = { ...uploads };
    delete others[messageId];
    return { uploads: upload === null ? others : { ...others, [messageId]: upload } };
  });
}

/** The words for what the computer said against a file. */
function refusal(error: unknown, { name }: FileAtHand): string {
  if (error instanceof RequestError && error.code === 'too_large') return strings.compose.noRoom(name);
  return errorText(error, strings.composer.sendFailed);
}

/** The files are no longer wanted, so the computer lets go of what it has of them. It does so by itself in time. */
export function letGo(deviceId: string, files: readonly object[]): void {
  for (const { upload_id } of files.filter(isAtHand)) {
    if (!begun.delete(upload_id)) continue;
    rpc('device.upload_cancel', { device_id: deviceId, upload_id }).catch(() => undefined);
  }
}

/**
 * Brings a message's files to the computer, one after the other. Resolves once all of them are there, with
 * whether any was still missing; rejects with `NotBrought`.
 */
export async function bringFiles(
  messageId: string,
  deviceId: string,
  files: readonly FileAtHand[],
): Promise<boolean> {
  const controller = new AbortController();
  const { signal } = controller;
  running.set(messageId, controller);
  const size = files.reduce((sum, file) => sum + file.size, 0);
  let before = 0;
  let missing = false;
  const show = (received: number, waiting: boolean): void => {
    if (!signal.aborted) note(messageId, { received, size, waiting });
  };
  const cancelled = new Promise<never>((_, reject) => {
    signal.addEventListener('abort', () => reject(new NotBrought('', true)));
  });

  const bringAll = async (): Promise<boolean> => {
    for (const file of files) {
      let there = 0;
      let answers = 0;
      const wasBegun = begun.has(file.upload_id);
      begun.add(file.upload_id);
      try {
        await bringFile({
          deviceId,
          uploadId: file.upload_id,
          file: file.file,
          begun: wasBegun,
          signal,
          onProgress: (received) => {
            answers += 1;
            there = received;
            show(before + there, false);
          },
          onWaiting: () => show(before + there, true),
        });
      } catch (error) {
        throw new NotBrought(refusal(error, file));
      }
      // One that was whole already takes the one answer that says so.
      if (!wasBegun || answers > 1) missing = true;
      before += file.size;
    }
    return missing;
  };

  show(0, false);
  try {
    return await Promise.race([bringAll(), cancelled]);
  } catch (error) {
    if (signal.aborted) letGo(deviceId, files);
    throw error;
  } finally {
    if (running.get(messageId) === controller) running.delete(messageId);
    note(messageId, null);
  }
}

/** Leaving the page ends what is on its way, so the browser asks first. */
const askFirst = (event: BeforeUnloadEvent): void => event.preventDefault();

useUploads.subscribe(({ uploads }, before) => {
  const any = Object.keys(uploads).length > 0;
  if (any === Object.keys(before.uploads).length > 0) return;
  if (any) globalThis.addEventListener('beforeunload', askFirst);
  else globalThis.removeEventListener('beforeunload', askFirst);
});
