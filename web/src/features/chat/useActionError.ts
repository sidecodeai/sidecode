import { useCallback, useEffect, useState } from 'react';
import { useChat, type ChatSession } from '../../stores/chat';
import { draftsEpoch, useDrafts } from '../../stores/drafts';
import type { SessionKey } from '../../stores/sessions';

/** Says why something failed, and of which request if it was about one, or that nothing is wrong (null). */
export type SayFailed = (reason: string | null, requestId?: string) => void;

/**
 * Whether a request has been settled, as far as the transcript tells. One that is not up to date tells
 * nothing by not having it.
 */
function isSettled(chat: ChatSession | undefined, requestId: string): boolean {
  if (chat === undefined) return false;
  for (const { event } of Object.values(chat.timeline.items)) {
    if (event.kind !== 'approval' && event.kind !== 'question') continue;
    if (event.request_id === requestId) return event.status !== 'pending';
  }
  return chat.historyLoaded && chat.subscription === 'live';
}

/**
 * Why the last thing asked for on the page of a conversation failed, and how whatever asks says so. The
 * page is one for all conversations and an answer takes its time, so what is said is kept with the
 * conversation it was asked in (`stores/drafts.ts`), and is there whenever that one is open. It goes when
 * it is dismissed, when something else is asked for there, when it is over (`stores/connection.ts`), and
 * when the request it was about is settled, in whichever app.
 */
export function useActionError(key: SessionKey): [string | null, SayFailed] {
  const failure = useDrafts((s) => s.failures[key]);
  const requestId = failure?.requestId;
  const settled = useChat((s) => requestId !== undefined && isSettled(s.sessions[key], requestId));
  useEffect(() => {
    if (settled) useDrafts.getState().setFailure(key, null);
  }, [settled, key]);

  const [account] = useState(draftsEpoch);
  const say = useCallback<SayFailed>(
    (reason, about) => {
      if (account !== draftsEpoch()) return;
      useDrafts.getState().setFailure(key, reason === null ? null : { reason, requestId: about });
    },
    [account, key],
  );

  return [settled ? null : (failure?.reason ?? null), say];
}
