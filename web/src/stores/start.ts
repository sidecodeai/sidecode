/**
 * The new-session page (`docs/DESIGN.md` § "The new session page"): what has
 * been chosen on it, and the start that is out.
 *
 * Both outlive the page. What was chosen waits beside the words typed there
 * (`useDrafts`, under `NEW_SESSION`), so whoever looks something up in another
 * conversation finds the page as they left it, and a start goes on while they
 * are away. In memory for the tab's life, and emptied on sign-out (`signOut`).
 */
import { create } from 'zustand';
import type { SessionOptions } from '../features/chat/sessionOptions';
import type { Session } from '../protocol/types';
import { useDrafts } from './drafts';
import type { SessionKey } from './sessions';

/** Where `useDrafts` keeps the words and files of a session that does not exist yet. */
export const NEW_SESSION = 'new';

export interface StartChoices {
  /** The computer the page has settled on; null before it has. */
  deviceId: string | null;
  /** The agent the person picked; null leaves it to the computer's first one. */
  agent: string | null;
  /** What they chose over the defaults of that agent. */
  options: SessionOptions;
  /** The folder; null is the one last used on the computer. */
  folder: string | null;
  /** Whether that folder was typed rather than picked from the computer's own. */
  typed: boolean;
  worktree: boolean;
}

/** One start. Its identity is how what follows it tells that a sign-out dropped it. */
export type StartRun = symbol;

/** Puts a session in front of the person, and resolves once the page has gone. */
export type LeavePage = (key: SessionKey) => Promise<void>;

interface StartState {
  choices: StartChoices;
  /** The start that is out, null when there is none. There is one at a time. */
  run: StartRun | null;
  /** The page that is open, null while the person is elsewhere. */
  leave: LeavePage | null;
  pickDevice: (deviceId: string) => void;
  pickAgent: (agent: string) => void;
  /** Chooses for an agent, which picks that agent as well: its options are nobody else's. */
  setOptions: (agent: string, patch: SessionOptions) => void;
  pickFolder: (path: string) => void;
  typeFolder: (path: string) => void;
  setWorktree: (worktree: boolean) => void;
  /**
   * Another session where this one is: on its computer, in its folder, with its agent (A82). What a
   * start that is out was given stays as it is.
   */
  chooseLike: (session: Pick<Session, 'device_id' | 'agent' | 'cwd'>) => void;
  /** Back to what the page opens with. */
  forgetChoices: () => void;
  /** Takes the one place a start has, or returns null when another has it. */
  begin: () => StartRun | null;
  end: () => void;
  /** Registers the page that is open; the function returned takes it away again. */
  openPage: (leave: LeavePage) => () => void;
  /** Sign-out: nothing of the previous account stays in the tab (`signOut`). */
  reset: () => void;
}

const NO_CHOICES: StartChoices = {
  deviceId: null,
  agent: null,
  options: {},
  folder: null,
  typed: false,
  worktree: false,
};

export const useStart = create<StartState>((set, get) => {
  /** Why the last start failed is about what had been chosen then, so it goes with a new choice. */
  const choose = (patch: Partial<StartChoices>): void => {
    set((state) => ({ choices: { ...state.choices, ...patch } }));
    useDrafts.getState().forgetRefusal(NEW_SESSION);
  };

  return {
    choices: NO_CHOICES,
    run: null,
    leave: null,

    // The lists of models and modes are the computer's, so the options go back
    // to its defaults. A folder picked from the other computer's own means
    // nothing here; one the person typed was meant.
    pickDevice: (deviceId) => {
      const { choices } = get();
      if (choices.deviceId === deviceId) return;
      choose({ deviceId, options: {}, folder: choices.typed ? choices.folder : null });
    },

    pickAgent: (agent) => choose({ agent, options: {} }),

    setOptions: (agent, patch) => {
      const { choices } = get();
      choose({ agent, options: { ...(choices.agent === agent ? choices.options : {}), ...patch } });
    },

    pickFolder: (folder) => choose({ folder, typed: false }),
    typeFolder: (folder) => choose({ folder, typed: true }),
    setWorktree: (worktree) => choose({ worktree }),
    chooseLike: ({ device_id: deviceId, agent, cwd: folder }) => {
      if (get().run === null) choose({ ...NO_CHOICES, deviceId, agent, folder });
    },
    forgetChoices: () => set({ choices: NO_CHOICES }),

    begin: () => {
      if (get().run !== null) return null;
      const run = Symbol('start');
      set({ run });
      return run;
    },

    end: () => set({ run: null }),

    openPage: (leave) => {
      set({ leave });
      return () => set((state) => (state.leave === leave ? { leave: null } : state));
    },

    // The page that is open closes with the sign-out and takes itself away.
    reset: () => set({ choices: NO_CHOICES, run: null }),
  };
});
