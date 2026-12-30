/**
 * A81 — the sessions an agent has on a computer, as `/resume` looks through them (PROTOCOL.md §8, rule 31):
 * which words a draft looks for, the pages of the answer, and opening one. Each conversation's field has a
 * list of its own, which is empty again as soon as it is shut.
 */
import { createStore, type StoreApi } from 'zustand';
import { rpc } from '../../lib/gateway';
import type { PastSession, Session } from '../../protocol/types';
import { useSessions } from '../../stores/sessions';

/** How long the typing has to pause before its words are asked for. */
export const PAUSE_MS = 250;

/** How many characters the device takes to look for. */
const QUERY_LIMIT = 200;

/** One row more than the list shows at once, so that its end is out of sight and coming to it can be seen. */
const FULL = 7;

const BEHIND_RESUME = /^\/resume[ \t]+([\s\S]*)$/i;

/** The words a draft looks for, none for every session; null for a draft that is not looking. */
export function pastQuery(draft: string): string | null {
  const words = BEHIND_RESUME.exec(draft)?.[1];
  if (words === undefined) return null;
  return [...words.trim().replace(/\s+/g, ' ')].slice(0, QUERY_LIMIT).join('');
}

export interface PastSessions {
  /** The words it is about; null while it is shut. */
  readonly query: string | null;
  /** The newest first, without the conversation itself. */
  readonly rows: readonly PastSession[];
  /** What became of the last page that was asked for: the rows are those before it. */
  readonly state: 'loading' | 'ready' | 'failed';
  readonly hasMore: boolean;
  /** The session that is on its way into the session list; the list takes no other one meanwhile. */
  readonly opening: string | null;
  search: (words: string) => void;
  /** The end of the rows has come in sight. */
  loadMore: () => void;
  /** Asks again for the page that could not be read. */
  retry: () => void;
  /**
   * Answers with the session to go to, once it is in the session list. Null where nobody waits for it any
   * more: the list is about other words by then, or shut.
   */
  open: (row: PastSession) => Promise<string | null>;
  shut: () => void;
}

const SHUT = { query: null, rows: [], state: 'loading', hasMore: false, opening: null } as const;

export function pastSessionsFor({
  device_id,
  agent,
  session_id: own,
}: Pick<Session, 'device_id' | 'agent' | 'session_id'>): StoreApi<PastSessions> {
  return createStore<PastSessions>()((set, get) => {
    /** What it is about now. An answer to anything before that is nobody's. */
    let about = Symbol('shut');
    let pause: ReturnType<typeof setTimeout> | undefined;
    let cursor: string | undefined;

    const begin = (patch: Partial<PastSessions>): void => {
      about = Symbol('query');
      clearTimeout(pause);
      cursor = undefined;
      set({ ...SHUT, ...patch });
    };

    /** The next page, and the one behind it where that moved the end too little to be out of sight. */
    const ask = async (): Promise<void> => {
      const asked = about;
      const { query } = get();
      try {
        const { sessions, next } = await rpc('device.sessions', {
          device_id,
          agent,
          ...(query ? { query } : {}),
          ...(cursor === undefined ? {} : { cursor }),
        });
        if (asked !== about) return;
        const { rows: before } = get();
        const known = new Set([own, ...before.map((row) => row.session_id)]);
        const rows = [...before, ...sessions.filter((row) => !known.has(row.session_id))];
        cursor = next;
        const isShort = next !== undefined && (rows.length < FULL || rows.length === before.length);
        set({ rows, hasMore: next !== undefined, state: isShort ? 'loading' : 'ready' });
        if (isShort) await ask();
      } catch {
        if (asked === about) set({ state: 'failed' });
      }
    };

    const askAgain = (): void => {
      set({ state: 'loading' });
      void ask();
    };

    return {
      ...SHUT,

      // Nothing is being typed where there are no words, so that waits for no pause.
      search: (query) => {
        if (get().query === query) return;
        begin({ query });
        if (query === '') void ask();
        else pause = setTimeout(() => void ask(), PAUSE_MS);
      },

      loadMore: () => {
        const { state, hasMore } = get();
        if (state === 'ready' && hasMore) askAgain();
      },

      retry: () => {
        if (get().state === 'failed') askAgain();
      },

      open: async ({ session_id, listed, archived = false }) => {
        if (get().opening !== null) return null;
        if (listed && !archived) return session_id;
        const asked = about;
        set({ opening: session_id });
        try {
          const { session } = await rpc('session.open', { device_id, agent, session_id });
          useSessions.getState().upsert(session);
          return asked === about ? session.session_id : null;
        } catch (err) {
          if (asked === about) throw err;
          return null;
        } finally {
          if (asked === about) set({ opening: null });
        }
      },

      shut: () => {
        if (get().query !== null) begin({});
      },
    };
  });
}
