import { useCallback, useEffect, useRef, type RefObject } from 'react';
import { queueRemoveText } from '../../lib/errors';
import { draftOf, draftsEpoch, useDrafts, type QueuedEdit } from '../../stores/drafts';
import type { SendMode } from '../../protocol/frames';
import type { Command, QueuedMessage } from '../../protocol/types';
import { lineRefusal } from './agentLine';
import { isRead, type AttachmentDraft } from './attachments';

export type Send = (
  text: string,
  attachments: readonly AttachmentDraft[],
  mode: SendMode,
  queueTs?: number,
) => Promise<void>;

/** How what an edit has made of a queued message leaves the field. */
export interface PutBack {
  /** The request that takes the words. Back into the line they go under the entry's `ts`. */
  by: (queueTs: number) => Promise<void>;
  /** Why that was refused, for the person to read. */
  reasonOf: (err: unknown) => string | null;
  /** Its files do not go along and stay in the field: a command takes none (A85). */
  leavesFiles: boolean;
}

interface Options {
  /** The session key the draft, and therefore the edit, belongs to. */
  draftKey: string;
  editing: QueuedEdit | null;
  field: RefObject<HTMLTextAreaElement | null>;
  /** What the session's agent offers now. */
  commands: readonly Command[];
  /** Take the message out of the line; rejects with the device's refusal. */
  onTake: ((queuedId: string) => Promise<void>) | undefined;
  onSend: Send;
  /** The composer's lines over the field: what went wrong, or nothing. */
  onErrors: (messages: string[]) => void;
  /** What else lets go of the field when it takes a message: a dictation, a polish note. */
  onBegin: () => void;
  /** The message is back in the line, and the draft that waited aside is back in the field. */
  onEnd: () => void;
}

/**
 * A43 — a queued message taken back into the field and put back again
 * (`docs/DESIGN.md` § "Up next"). The edit itself is the session's and lives in
 * the drafts store; this hook runs the two round trips around it.
 */
export function useQueuedEdit({
  draftKey,
  editing,
  field,
  commands,
  onTake,
  onSend,
  onErrors,
  onBegin,
  onEnd,
}: Options) {
  const taking = useRef(false);
  const caretToEnd = useRef(false);

  // The words arrive with the caret after them and the field in hand.
  useEffect(() => {
    if (!caretToEnd.current || !editing) return;
    caretToEnd.current = false;
    const el = field.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(el.value.length, el.value.length);
  }, [editing, field]);

  /**
   * The message leaves the line before the field takes it, so the device
   * cannot deliver words that are still changing. `not_found` means the device
   * took it first: nothing opens, and one line says so.
   */
  const begin = useCallback(
    async (item: QueuedMessage) => {
      if (!onTake || taking.current || useDrafts.getState().drafts[draftKey]?.editing) return;
      taking.current = true;
      try {
        await onTake(item.id);
      } catch (err) {
        onErrors([queueRemoveText(err)]);
        return;
      } finally {
        taking.current = false;
      }
      onBegin();
      onErrors([]);
      caretToEnd.current = true;
      useDrafts.getState().beginEdit(draftKey, { ts: item.ts, text: item.text });
    },
    [draftKey, onTake, onErrors, onBegin],
  );

  /**
   * The field holds the words until the gateway answers: accepted or uncertain,
   * the edit ends and the draft that waited aside comes back, and the files that
   * stay join its own as those of a refused send do; refused, the words stay where
   * they are and the edit goes on. The reason waits there with them, as the person
   * may have left the page by then. If they have signed out, nothing of it is the
   * next one's.
   */
  const putBack = useCallback(
    ({ by, reasonOf, leavesFiles }: PutBack) => {
      const drafts = useDrafts.getState();
      const edit = drafts.drafts[draftKey]?.editing;
      if (!edit || edit.sending) return;
      const account = draftsEpoch();
      drafts.setEditSending(draftKey, true);
      onErrors([]);
      by(edit.ts)
        .then(() => {
          if (account !== draftsEpoch()) return;
          // Those that are there now: one can be taken out while the words are on their way.
          const { attachments } = draftOf(draftKey)(useDrafts.getState());
          const leaves = leavesFiles ? attachments.filter(isRead) : [];
          useDrafts.getState().endEdit(draftKey);
          if (leaves.length > 0) {
            useDrafts.getState().refuse(draftKey, { text: '', attachments: leaves, reason: null });
          }
          onEnd();
        })
        .catch((err: unknown) => {
          if (account !== draftsEpoch()) return;
          useDrafts.getState().setEditSending(draftKey, false);
          useDrafts.getState().refuse(draftKey, { text: '', attachments: [], reason: reasonOf(err) });
        });
    },
    [draftKey, onErrors, onEnd],
  );

  /** Cancel is a put-back of the words as they were queued, and nothing else. */
  const cancel = useCallback(() => {
    const edit = useDrafts.getState().drafts[draftKey]?.editing;
    if (!edit) return;
    putBack({
      by: (queueTs) => onSend(edit.original, [], 'queue', queueTs),
      reasonOf: (err) => lineRefusal(err, { text: edit.original, attachments: [] }, commands),
      leavesFiles: false,
    });
  }, [draftKey, commands, putBack, onSend]);

  return { begin, putBack, cancel };
}
