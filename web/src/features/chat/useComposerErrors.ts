import { useCallback, useState } from 'react';
import { draftsEpoch, useDrafts } from '../../stores/drafts';
import type { RefusedSend } from '../../stores/returned';
import { useIsOver } from './useIsOver';

/**
 * What went wrong, as the lines over the composer's field say it: the last
 * message, command, answer or file. They are about one attempt, so whatever is
 * said next replaces all of them, and a send or a dismissal leaves none. One that
 * is over goes by itself (`useIsOver`). What is sent out of a walk takes nothing of
 * the draft along that waits behind it, why that came back included.
 *
 * Why a send came back, or a file could not be read, waits in the store with the
 * draft, as the person may have left the page by then, until they change what came
 * back or it is over (`stores/connection.ts`). That is all the new-session page ever
 * has about its computer, so it leaves out `online`.
 */
export function useComposerErrors(draftKey: string, refused: readonly string[], online = true) {
  const [errors, setErrors] = useState<readonly string[]>([]);
  const isOver = useIsOver(online);
  if (errors.some(isOver)) setErrors(errors.filter((sentence) => !isOver(sentence)));

  const say = useCallback(
    (messages: string[], overDraft = false) => {
      setErrors(messages);
      if (!overDraft) useDrafts.getState().forgetRefusal(draftKey);
    },
    [draftKey],
  );
  const [account] = useState(draftsEpoch);
  /**
   * A send came back. Where the field shows none of it, because it holds a queued
   * message, the reason is said on this page alone, to whoever has stayed. Nothing
   * comes back to an account that has signed out.
   */
  const takeBack = useCallback(
    (send: RefusedSend) => {
      if (account !== draftsEpoch()) return;
      useDrafts.getState().takeBack(draftKey, send, setErrors);
    },
    [account, draftKey],
  );
  /** Files come in several goes, so what one of them has to say joins the rest. */
  const add = useCallback(
    (messages: string[]) => setErrors((current) => [...new Set([...current, ...messages])]),
    [],
  );

  const all = refused.length === 0 ? errors : [...new Set([...refused, ...errors])];
  return { errors: all, say, takeBack, add };
}
