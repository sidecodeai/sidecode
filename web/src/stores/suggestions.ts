/**
 * A83 — the replies the gateway suggested for the conversations of this tab
 * (`docs/DESIGN.md` § "The composer"). Each is the answer to one state of a
 * transcript, which its last `seq` names, and so is an answer without words:
 * what was answered is not asked for again until the transcript goes on.
 *
 * The words are the account's conversations in brief, so they are kept in
 * memory alone and go at sign-out.
 */
import { create } from 'zustand';
import { rpc } from '../lib/gateway';
import { sessionKey, type SessionKey } from './sessions';

/** What the gateway answered for a state of a transcript: a line, or nothing to suggest. */
export interface Suggestion {
  seq: number;
  text: string | null;
}

interface SuggestionsState {
  /** The last answer for each conversation. */
  suggestions: Record<SessionKey, Suggestion>;
  /**
   * Ask for the state `seq`. An answer that comes when it `isWanted` no more is
   * let go, and a request that failed has none: either may be asked for again.
   */
  ask: (deviceId: string, sessionId: string, seq: number, isWanted: () => boolean) => Promise<void>;
  /** Sign-out: nothing of the previous account stays in the tab (`signOut`). */
  reset: () => void;
}

export const useSuggestions = create<SuggestionsState>((set) => ({
  suggestions: {},

  ask: async (deviceId, sessionId, seq, isWanted) => {
    const answer = await rpc('suggestion.get', { session_id: sessionId }).catch(() => null);
    if (answer === null || !isWanted()) return;
    const key = sessionKey(deviceId, sessionId);
    set((s) => ({ suggestions: { ...s.suggestions, [key]: { seq, text: answer.text || null } } }));
  },

  reset: () => set({ suggestions: {} }),
}));
