/**
 * A83 — the reply the empty field shows while the agent waits for one (`docs/DESIGN.md` § "The
 * composer", `protocol/PROTOCOL.md` rule 30). It is asked for once the conversation has waited for a
 * message a moment with the page in front of the person, and shown for as long as the conversation
 * stands as it did: whatever takes its place in the field only hides it.
 */
import { useEffect } from 'react';
import type { Session } from '../../protocol/types';
import { useChat, type ChatSession } from '../../stores/chat';
import { useConnection } from '../../stores/connection';
import { useFront } from '../../stores/front';
import { usePreferences } from '../../stores/preferences';
import { sessionKey } from '../../stores/sessions';
import { useSuggestions } from '../../stores/suggestions';

/** How long a conversation waits for a message before a reply is asked for: a turn's end comes in several events. */
export const SETTLE_MS = 600;

/** The gateway suggests replies, and the account turned them on. */
function useTurnedOn(): boolean {
  const offered = useConnection((s) => s.suggestions?.enabled === true);
  const permitted = usePreferences((s) => s.preferences?.suggestions === true);
  return offered && permitted;
}

/** The transcript is the conversation's latest, so its last `seq` names the state it is in. */
const isCurrent = (chat: ChatSession | undefined): boolean =>
  chat !== undefined && chat.subscription === 'live' && chat.historyLoaded && !chat.repairing;

/** `waits`: the conversation waits for a message and the field holds nothing (`waitsForReply`). */
export function useSuggestion({ device_id: deviceId, session_id: sessionId }: Session, waits: boolean): string | null {
  const key = sessionKey(deviceId, sessionId);
  const turnedOn = useTurnedOn();
  const seq = useChat((s) => s.sessions[key]?.timeline.lastSeq ?? 0);
  const current = useChat((s) => isCurrent(s.sessions[key]));
  const isAnswered = useChat((s) => s.sessions[key]?.timeline.optimistic.length !== 0);
  const isInFront = useFront((s) => s.key === key);
  const held = useSuggestions((s) => s.suggestions[key]);
  const isHeld = held?.seq === seq;

  // A message on its way has left the field empty, and the answer it gives is the person's own.
  const fits = turnedOn && waits && !isAnswered;
  // Nothing was said yet where there is no event, so there is nothing to answer.
  const asks = fits && current && isInFront && seq > 0 && !isHeld;

  useEffect(() => {
    if (!asks) return;
    let isWanted = true;
    const settling = setTimeout(
      () => void useSuggestions.getState().ask(deviceId, sessionId, seq, () => isWanted),
      SETTLE_MS,
    );
    return () => {
      isWanted = false;
      clearTimeout(settling);
    };
  }, [asks, deviceId, sessionId, seq]);

  return fits && isHeld ? held.text : null;
}
