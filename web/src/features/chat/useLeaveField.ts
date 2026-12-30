/**
 * What was in the field has gone where it was meant for. The note about its words goes along, and so does what
 * went wrong with them. A draft that waited behind an input of the past is in the field again, and the press
 * that sent that, or the one right behind, was not meant for it.
 */
import { useCallback } from 'react';
import { useDrafts, type Draft } from '../../stores/drafts';
import { waitingDraft } from '../../stores/inputHistory';

interface Options {
  draftKey: string;
  draft: Draft;
  /** The dictation and the polish behind the draft are done with. */
  forget: () => void;
  /** Send is not taken for a moment (`useSendGuard`). */
  holdSend: () => void;
  /** The line that says what went wrong, or nothing. `overDraft`: the draft itself waits behind a walk. */
  onErrors: (messages: string[], overDraft: boolean) => void;
}

/** Its files go only with a message. */
export type LeaveField = (what: 'words' | 'all') => void;

export function useLeaveField({ draftKey: key, draft, forget, holdSend, onErrors }: Options): LeaveField {
  const isWalking = draft.walk !== null;
  const draftWaits = waitingDraft(draft) !== null;
  return useCallback(
    (what) => {
      forget();
      // First, since clearing the field lets in what waited, with a reason of its own.
      onErrors([], isWalking);
      if (what === 'all') useDrafts.getState().clear(key);
      else useDrafts.getState().clearText(key);
      if (draftWaits) holdSend();
    },
    [key, isWalking, draftWaits, forget, holdSend, onErrors],
  );
}
