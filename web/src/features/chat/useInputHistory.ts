/**
 * The walk through a conversation's inputs with Up and Down (`docs/DESIGN.md` § "The composer"), as the
 * field drives it. The rules are in `stores/inputHistory.ts` and the walk is kept with the draft
 * (`stores/drafts.ts`), which every way out of it leads back to, leaving the conversation included.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, type KeyboardEvent, type RefObject } from 'react';
import { draftOf, useDrafts } from '../../stores/drafts';
import {
  draftBack,
  goesToHistory,
  newerInput,
  olderInput,
  showsPastInput,
  stepTo,
  type InputWalk,
  type PastInput,
  type WalkedField,
} from '../../stores/inputHistory';
import { caretIn } from './caretLine';
import { hasOlderInputs, inputsAtHand, readOlderInputs } from './olderInputs';

export interface InputHistory {
  /** True when the key was the history's. */
  onKeyDown: (e: KeyboardEvent<HTMLTextAreaElement>) => boolean;
  /** An input was picked from the list. */
  take: (input: PastInput) => void;
  /** The draft that waits behind the walk was picked there. */
  takeDraft: () => void;
}

interface Options {
  draftKey: string;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  walk: InputWalk | null;
  /** The field is on and holds no queued message, nothing writes in it but the person, and no page asks about its words. */
  free: boolean;
  isComposing: () => boolean;
  /** An Enter is about to send what the field holds, which would stay in it behind another step. */
  isSending: () => boolean;
  /** The field is about to hold other words, which the person asked for. */
  onStep: () => void;
  /** Send is not taken for a moment. */
  holdSend: () => void;
  /**
   * Up went behind the oldest input at hand and waits for an older page. False again with whatever the
   * person does next with the field; a Send says so itself, as it may find no words in it to take out.
   */
  wantsOlderRef: RefObject<boolean>;
}

/**
 * Call it behind `useFieldFit`, which gives the field its height for the new words, and behind
 * `useComposerVoice`: a dictation that goes on without the field takes its words out of it first.
 */
export function useInputHistory(options: Options): InputHistory {
  const { draftKey: key, fieldRef, walk, free, isSending, onStep } = options;
  useEndInSight(fieldRef, walk);
  useEffect(() => () => useDrafts.getState().endWalk(key), [key]);

  const step = useCallback(
    (next: WalkedField) => {
      onStep();
      useDrafts.getState().setWalked(key, next);
    },
    [key, onStep],
  );
  const searchOlder = useOlderPages(options, step);

  const goOlder = (): boolean => {
    const field = fieldNow(key);
    const next = olderInput(field, inputsAtHand(key));
    if (next !== null && next !== field) step(next);
    else if (hasOlderInputs(key)) searchOlder();
    else return next !== null;
    return true;
  };

  const goNewer = (): boolean => {
    const next = newerInput(fieldNow(key), inputsAtHand(key));
    if (next !== null) step(next);
    return next !== null;
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>): boolean => {
    if (!free || isSending() || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return false;
    const isUp = e.key === 'ArrowUp';
    const caret = caretIn(e.currentTarget, e, showsPastInput(fieldNow(key)));
    if (!goesToHistory(isUp ? 'up' : 'down', caret)) return false;
    const used = isUp ? goOlder() : goNewer();
    if (used) e.preventDefault();
    return used;
  };

  return {
    onKeyDown,
    take: (input) => step(stepTo(fieldNow(key), input)),
    takeDraft: () => step(draftBack(fieldNow(key))),
  };
}

/** What the field holds this moment: a held key comes sooner than the next render. */
const fieldNow = (key: string): WalkedField => draftOf(key)(useDrafts.getState());

/**
 * Goes on by itself behind the oldest input at hand. The step is taken once an older page brought one,
 * unless the person did anything else with the field meanwhile. That it holds the same words again says
 * nothing: a message that was sent from the empty field is an input at hand by then, and would be back in
 * it for a second Enter.
 */
function useOlderPages(
  { draftKey: key, free, isComposing, isSending, holdSend, wantsOlderRef }: Options,
  step: (next: WalkedField) => void,
): () => void {
  const isReading = useRef(false);
  const mayStep = useRef(free);
  useLayoutEffect(() => {
    mayStep.current = free;
    return () => {
      mayStep.current = false;
    };
  }, [free]);
  useEffect(
    () =>
      useDrafts.subscribe((state, before) => {
        const now = draftOf(key)(state);
        const was = draftOf(key)(before);
        if (now.text !== was.text || now.walk !== was.walk) wantsOlderRef.current = false;
      }),
    [key, wantsOlderRef],
  );

  /** The step to an older input, or null as long as there is none. */
  const next = (): WalkedField | null => {
    const field = fieldNow(key);
    const older = olderInput(field, inputsAtHand(key));
    return older === field ? null : older;
  };

  // What is being read serves every press that comes meanwhile.
  return () => {
    wantsOlderRef.current = true;
    if (isReading.current) return;
    isReading.current = true;
    void readOlderInputs(key, () => !wantsOlderRef.current || next() !== null).then(() => {
      isReading.current = false;
      const older = wantsOlderRef.current ? next() : null;
      wantsOlderRef.current = false;
      if (older === null || !mayStep.current || isComposing() || isSending()) return;
      step(older);
      // It came by itself, and nobody has read it yet.
      holdSend();
    });
  };
}

/**
 * Whatever the walk puts into the field, the draft at its end included, is there with its last line in
 * sight and the caret behind it.
 */
function useEndInSight(fieldRef: RefObject<HTMLTextAreaElement | null>, walk: InputWalk | null): void {
  const before = useRef(walk);
  useLayoutEffect(() => {
    if (before.current === walk) return;
    before.current = walk;
    const field = fieldRef.current;
    if (field === null) return;
    field.scrollTop = field.scrollHeight;
    // Safari moves the focus to a field whose selection is set.
    if (field === document.activeElement) field.setSelectionRange(field.value.length, field.value.length);
  }, [fieldRef, walk]);
}
