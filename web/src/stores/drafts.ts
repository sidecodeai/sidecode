/**
 * What has been typed and attached for a conversation, keyed by session key.
 *
 * `docs/DESIGN.md` § "The composer" — **A draft belongs to its session**: words
 * typed and files attached for one session stay with it when another is opened,
 * and are found again on return. The composer used to keep both in its own
 * component state, which the router reused across a session switch, so A's
 * words were sent to B. They live here instead: the composer reads the entry
 * its session names and writes back to the same one.
 *
 * What failed of the rest a person did there, a decision or a Stop, is kept
 * beside them for the same reason (`failures`): they may be in another
 * conversation by the time that is known, and it is nothing to do with that one.
 *
 * In memory for the tab's life, and emptied on sign-out with every other store
 * (`signOut`). Nothing is persisted: a draft is not worth a round trip, and a
 * shared browser must not hand it to the next account.
 */
import { create } from 'zustand';
import {
  thatFit,
  tooMany,
  type AttachmentDraft,
  type DraftFile,
  type FileToCome,
} from '../features/chat/attachments';
import { strings } from '../strings';
import { draftBack, waitingDraft, walkEnded, type InputWalk, type WalkedField } from './inputHistory';
import { bringsNothing, bringsTooMany, changesReturned, refill, type Held, type RefusedSend } from './returned';
import { comeBack, dropWaiting, fieldOf, forgetWaiting, letAllIn } from './returning';

/**
 * A43 — a queued message taken out of the line to be edited (`docs/DESIGN.md`
 * § "Up next"). The field holds its words; what the field held when the tap
 * came waits aside, and comes back the moment the edited words are back in the
 * line. It is part of the draft, so it survives a switch to another
 * conversation the way the words do.
 */
export interface QueuedEdit {
  /** The entry's `ts`, sent back as `queue_ts` so the words keep their place. */
  ts: number;
  /** The words as they were queued, which Cancel puts back. */
  original: string;
  /** What the field held when the edit began. */
  aside: Held;
  /** The words are on their way back, so nothing is sent a second time meanwhile. */
  sending: boolean;
}

export interface Draft extends Held {
  /** A43: the queued message the field is editing, when it is editing one. */
  editing: QueuedEdit | null;
  /**
   * The walk through what was sent, while one is under way (`stores/inputHistory.ts`): `text` is then
   * the input the field shows, and the person's own words wait in here. Never while `editing`, and
   * never in a conversation that is not open.
   */
  walk: InputWalk | null;
  /**
   * The files that wait behind the walk with those words: the ones that were there when it began. They
   * stay with the draft whatever is sent meanwhile (`filesThatGo`). Beside the walk and not in it, as
   * the field takes every change of that for a step, and a file that has been read is none.
   */
  filesBehind: readonly DraftFile[];
  /**
   * Why what was sent came back, or a file did not come, as the sentences the
   * person reads over the field. They wait with the draft, not in the composer:
   * its page may be left by then, as the new-session page always is after a
   * send, and whichever composer opens the session says why. They go with the
   * first change to what came back, which they are no longer about then. A walk
   * past it changes nothing of it, nor does what is sent out of the walk.
   */
  refused: readonly string[];
}

/** Why something else that was asked for in a conversation failed (`useActionError`). */
export interface Failure {
  reason: string;
  /** The request it was a decision on or an answer to, if it was: there is nothing to say once that is settled. */
  requestId?: string;
}

/** Stable identity, so a session nobody has typed into does not redraw. */
export const EMPTY_DRAFT: Draft = {
  text: '',
  attachments: [],
  returned: null,
  returnedCommand: null,
  returnedFiles: [],
  editing: null,
  walk: null,
  filesBehind: [],
  refused: [],
};

/**
 * A57 — whether dictated words arriving now belong to the draft set aside
 * rather than to the field. They belong to the draft the mic was pressed on:
 * the field holds it unless it is editing a queued message the dictation did
 * not start in (`editTs`, null outside any edit), or that edit is on its way
 * back into the line.
 */
export function landsAside(draft: Draft | undefined, editTs: number | null): boolean {
  const edit = draft?.editing;
  return edit != null && (edit.ts !== editTs || edit.sending);
}

/**
 * The files that go with what the field holds. Those of a draft that waits behind a walk do not, and one
 * attached meanwhile does, as one that is attached to a queued message while that is edited.
 */
export const filesThatGo = ({ attachments, filesBehind }: Draft): DraftFile[] =>
  attachments.filter((file) => !filesBehind.includes(file));

interface DraftsState {
  drafts: Record<string, Draft>;
  /** What failed last in each conversation, by the same key as its draft. */
  failures: Record<string, Failure>;
  setText: (key: string, text: string) => void;
  /** A step of the walk through what was sent, the one that ends it included. */
  setWalked: (key: string, field: WalkedField) => void;
  /** The conversation is left: its draft is what the person wrote, not what they were looking at. */
  endWalk: (key: string) => void;
  /**
   * Append files to a draft, never past the contract's cap, which counts those
   * still being read as well. Returns how many were dropped, from the end.
   */
  addAttachments: (key: string, files: readonly DraftFile[]) => number;
  removeAttachment: (key: string, index: number) => void;
  /**
   * A file that was still being read has been. It goes where its place is, in
   * the field or in the draft set aside. The place is gone if it was taken out,
   * if the draft was sent or the account signed out, and then so is the file.
   */
  fileRead: (key: string, place: FileToCome, data: string) => void;
  /** It could not be read. If it was still wanted, that is said over the field. */
  fileFailed: (key: string, place: FileToCome) => void;
  /**
   * Hand back everything a refused send took, and keep the reason. It goes in
   * front of newer words and behind another that came back (`refill`), as soon
   * as the field is free for it (`stores/returning.ts`). While a queued message
   * is edited the person's own draft is the one set aside, so that one takes it.
   */
  refuse: (key: string, send: RefusedSend) => void;
  /**
   * The same for what was sent from the conversation itself. Where the field
   * shows none of what came back, the reason would be read as one about the
   * words that are there, so it is not kept: `say` has it then, for the page
   * that is still there to say, and nothing where it waits with the draft.
   */
  takeBack: (
    key: string,
    send: RefusedSend,
    say: (reasons: readonly string[]) => void,
  ) => void;
  /** Why something came back is no longer about what the field holds. */
  forgetRefusal: (key: string) => void;
  /** Why some sends came back, or other things failed, is over, in whichever conversations. */
  forgetRefusals: (isOver: (reason: string, key: string) => boolean) => void;
  /** What failed last in a conversation, or nothing any more (null). */
  setFailure: (key: string, failure: Failure | null) => void;
  /**
   * A43: the device has let go of a queued message, so the field takes its
   * words and sets aside what it held, with what still waited to go into it.
   * One edit at a time: the list offers no second one while a message is being
   * edited. A walk through what was sent is over with it.
   */
  beginEdit: (key: string, entry: { ts: number; text: string }) => void;
  /** A43: the edited words left for the device, or came back refused. */
  setEditSending: (key: string, sending: boolean) => void;
  /** A43: the words are back in the line, so the field takes back what it held. */
  endEdit: (key: string) => void;
  /** A57: rewrite the draft set aside while a queued message is edited. */
  setAside: (key: string, text: string) => void;
  /** The words have left and the files stay: an answer and a command carry none. */
  clearText: (key: string) => void;
  /**
   * All of it has left. What waited to go in is the draft from now on, and so it is with the words
   * alone. If it was an input of the past that left, what was being written before it was shown is back,
   * and its files were never away.
   */
  clear: (key: string) => void;
  reset: () => void;
}

/** Whether a draft holds nothing worth an entry of its own. */
function isEmpty(draft: Draft): boolean {
  return (
    draft.text.length === 0 &&
    draft.attachments.length === 0 &&
    draft.editing === null &&
    draft.walk === null &&
    draft.refused.length === 0
  );
}

/** The draft that takes what comes back: the field's, or the one set aside while a queued message is edited. */
const takerOf = (draft: Draft): Held => draft.editing?.aside ?? draft;

/** The draft with this in the place of what took something back. */
const withTaker = (draft: Draft, held: Held): Draft =>
  draft.editing ? { ...draft, editing: { ...draft.editing, aside: held } } : { ...draft, ...held };

/**
 * Whether why a send came back is about what the field shows. It is not while the field holds a queued
 * message, nor over newer words if the send had nothing to give back.
 */
function isAboutTheField(draft: Draft, send: RefusedSend): boolean {
  if (draft.editing !== null) return false;
  return !bringsNothing(send) || draft.text === '' || draft.text === draft.returned;
}

/** What there is to say of a refused send: why, and that its files are more than there is room for. */
const reasonsOf = (held: Held, send: RefusedSend): string[] => [
  ...(send.reason === null ? [] : [send.reason]),
  ...(bringsTooMany(held, send) ? [tooMany(held.attachments, send.attachments)] : []),
];

/** The draft with this instead of a file that was being read; the same draft if that has no place in it. */
function replaceFile(draft: Draft, place: FileToCome, by: AttachmentDraft[]): Draft {
  const swap = (files: readonly DraftFile[]): DraftFile[] =>
    files.flatMap((file) => (file === place ? by : [file]));
  const { attachments, filesBehind, editing } = draft;
  if (attachments.includes(place)) {
    return { ...draft, attachments: swap(attachments), filesBehind: swap(filesBehind) };
  }
  if (!editing?.aside.attachments.includes(place)) return draft;
  const aside = { ...editing.aside, attachments: swap(editing.aside.attachments) };
  return { ...draft, editing: { ...editing, aside } };
}

/** The reasons with these, each of them once. */
const withReasons = (draft: Draft, reasons: readonly string[]): Draft => ({
  ...draft,
  refused: [...new Set([...draft.refused, ...reasons])],
});

/** The draft without the reasons that are over. */
function forget(draft: Draft, isOver: (reason: string) => boolean): Draft {
  const refused = draft.refused.filter((reason) => !isOver(reason));
  return refused.length === draft.refused.length ? draft : { ...draft, refused };
}

/** The draft with these words in the field. Those that came back are not there to be changed while they wait behind a walk. */
function withText(draft: Draft, text: string): Draft {
  if (draft.text === text) return draft;
  const isOver = draft.walk === null && changesReturned(draft, text);
  return { ...draft, text, refused: isOver ? [] : draft.refused };
}

/** The files behind a step of the walk. A draft without a word does not wait, and its files go with the input. */
function behind(step: WalkedField, draft: Draft): readonly DraftFile[] {
  if (waitingDraft(step) === null) return [];
  return draft.walk === null ? draft.attachments : draft.filesBehind;
}

const withWalked = (draft: Draft, step: WalkedField): Draft => ({
  ...draft,
  text: step.text,
  walk: step.walk,
  filesBehind: behind(step, draft),
});

/** The draft without the walk that is under way in it. */
const offTheWalk = (draft: Draft): Draft =>
  draft.walk === null ? draft : withWalked(draft, walkEnded(draft));

/** Whether a refused send brought back anything of the draft that is still there. */
const hasReturned = ({ attachments, returned, returnedCommand, returnedFiles }: Held): boolean =>
  returned !== null ||
  returnedCommand !== null ||
  returnedFiles.some((file) => attachments.includes(file));

/**
 * The draft once what the field shows has left: what was being written before an input of the past was
 * shown is back in it, with why that or a file of it came back, if it had.
 */
function withoutWords(draft: Draft): Draft {
  const refused = waitingDraft(draft) !== null && hasReturned(draft) ? draft.refused : [];
  return { ...withWalked(draft, draftBack(draft)), refused };
}

/** The same once the files that go with it have left as well. */
function withoutAny(draft: Draft): Draft {
  const { text, returned, returnedCommand, refused } = withoutWords(draft);
  const stays = (file: DraftFile): boolean => draft.filesBehind.includes(file);
  return {
    ...EMPTY_DRAFT,
    text,
    attachments: draft.attachments.filter(stays),
    returned,
    returnedCommand,
    returnedFiles: draft.returnedFiles.filter(stays),
    refused,
  };
}

function write(
  state: DraftsState,
  key: string,
  update: (draft: Draft) => Draft,
): Partial<DraftsState> {
  const previous = state.drafts[key] ?? EMPTY_DRAFT;
  const next = update(previous);
  if (next === previous) return {};
  if (isEmpty(next)) {
    if (!state.drafts[key]) return {};
    const drafts = { ...state.drafts };
    delete drafts[key];
    return { drafts };
  }
  return { drafts: { ...state.drafts, [key]: next } };
}

/** Bumped by `reset`: what was asked for before it, somebody asked who has left. */
let epoch = 0;

/**
 * Which account's turn it is. A sign-out refuses whatever is still out, and what
 * was asked for in the last one's turn must not write into the next one's tab.
 */
export const draftsEpoch = (): number => epoch;

/**
 * Puts what a send took back into its draft, with the reason if it is to wait there. Returns what there is to say.
 * It joins the person's own words, so a walk through what was sent is over first.
 */
function land(key: string, send: RefusedSend, keeps: boolean): string[] {
  const now = draftOf(key)(useDrafts.getState());
  const draft = bringsNothing(send) ? now : offTheWalk(now);
  const before = takerOf(draft);
  const after = refill(before, send);
  const reasons = reasonsOf(before, send);
  if (after !== before && draft.editing === null) fieldOf(key)?.onReturn(before, send);
  const filled = withTaker(draft, after);
  useDrafts.setState((state) =>
    write(state, key, () => (keeps ? withReasons(filled, reasons) : filled)),
  );
  return reasons;
}

/** The same once the field is free for it. A send with nothing to give back has nothing to wait for. */
function landWhenFree(key: string, send: RefusedSend, landNow: (send: RefusedSend) => void): void {
  if (bringsNothing(send)) landNow(send);
  else comeBack(key, { send, land: landNow });
}

export const useDrafts = create<DraftsState>((set, get) => ({
  drafts: {},
  failures: {},

  setText: (key, text) => set((state) => write(state, key, (draft) => withText(draft, text))),

  setWalked: (key, field) => set((state) => write(state, key, (draft) => withWalked(draft, field))),

  endWalk: (key) => {
    if (draftOf(key)(get()).walk !== null) set((state) => write(state, key, offTheWalk));
  },

  addAttachments: (key, files) => {
    if (files.length === 0) return 0;
    const taken = thatFit(draftOf(key)(get()).attachments, files);
    set((state) =>
      write(state, key, (draft) => ({ ...draft, attachments: [...draft.attachments, ...taken] })),
    );
    return files.length - taken.length;
  },

  removeAttachment: (key, index) =>
    set((state) =>
      write(state, key, (draft) => ({
        ...draft,
        attachments: draft.attachments.filter((_, i) => i !== index),
        refused: draft.returnedFiles.some((file) => file === draft.attachments[index]) ? [] : draft.refused,
      })),
    ),

  fileRead: (key, place, data) =>
    set((state) =>
      write(state, key, (draft) => replaceFile(draft, place, [{ ...place, data_base64: data }])),
    ),

  fileFailed: (key, place) =>
    set((state) =>
      write(state, key, (draft) => {
        const without = replaceFile(draft, place, []);
        if (without === draft) return draft;
        return withReasons(without, [strings.compose.attachFailed(place.name)]);
      }),
    ),

  refuse: (key, send) => landWhenFree(key, send, (back) => void land(key, back, true)),

  takeBack: (key, send, say) =>
    landWhenFree(key, send, (back) => {
      const keeps = isAboutTheField(draftOf(key)(get()), back);
      const reasons = land(key, back, keeps);
      say(keeps ? [] : reasons);
    }),

  forgetRefusal: (key) =>
    set((state) => write(state, key, (draft) => forget(draft, () => true))),

  forgetRefusals: (isOver) => {
    for (const key of Object.keys(get().drafts)) {
      set((state) => write(state, key, (draft) => forget(draft, (reason) => isOver(reason, key))));
    }
    for (const [key, { reason }] of Object.entries(get().failures)) {
      if (isOver(reason, key)) get().setFailure(key, null);
    }
    forgetWaiting(isOver);
  },

  setFailure: (key, failure) =>
    set(({ failures }) => {
      if (failure !== null) return { failures: { ...failures, [key]: failure } };
      if (!failures[key]) return {};
      const others = { ...failures };
      delete others[key];
      return { failures: others };
    }),

  beginEdit: (key, entry) => {
    letAllIn(key);
    set((state) =>
      write(state, key, (before) => {
        const draft = offTheWalk(before);
        const { text, attachments, returned, returnedCommand, returnedFiles } = draft;
        return {
          ...draft,
          text: entry.text,
          attachments: [],
          returned: null,
          returnedCommand: null,
          returnedFiles: [],
          editing: {
            ts: entry.ts,
            original: entry.text,
            aside: { text, attachments, returned, returnedCommand, returnedFiles },
            sending: false,
          },
        };
      }),
    );
  },

  setEditSending: (key, sending) =>
    set((state) =>
      write(state, key, (draft) =>
        draft.editing && draft.editing.sending !== sending
          ? { ...draft, editing: { ...draft.editing, sending } }
          : draft,
      ),
    ),

  endEdit: (key) =>
    set((state) =>
      write(state, key, (draft) =>
        draft.editing ? { ...draft, ...draft.editing.aside, editing: null } : draft,
      ),
    ),

  setAside: (key, text) =>
    set((state) =>
      write(state, key, (draft) =>
        draft.editing && draft.editing.aside.text !== text
          ? {
              ...draft,
              editing: { ...draft.editing, aside: { ...draft.editing.aside, text } },
            }
          : draft,
      ),
    ),

  clearText: (key) => {
    set((state) => write(state, key, withoutWords));
    letAllIn(key);
  },

  clear: (key) => {
    set((state) => write(state, key, withoutAny));
    letAllIn(key);
  },

  reset: () => {
    epoch += 1;
    dropWaiting();
    set({ drafts: {}, failures: {} });
  },
}));

export const draftOf =
  (key: string) =>
  (state: DraftsState): Draft =>
    state.drafts[key] ?? EMPTY_DRAFT;
