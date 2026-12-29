/**
 * What a refused send brings back into the field that is on screen (`docs/DESIGN.md` § "The composer",
 * **What comes back never writes over anything**). The person may be writing the next message in it, so
 * nothing goes in while something else is writing there, and they go on where they were: words put in
 * front of theirs would leave the caret at the very end, which is where a browser puts it when a field
 * is given other words.
 */
import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';
import { placeAfter, refill, type Held, type Sent } from '../../stores/returned';
import { letIn, openField } from '../../stores/returning';

/** Where the person is in the field once its words are these. */
interface Place {
  readonly text: string;
  readonly start: number;
  readonly end: number;
  readonly direction: HTMLTextAreaElement['selectionDirection'];
  /** How much of the words is out of sight under the field, which more words in front do not change; else null. */
  readonly below: number | null;
}

interface Options {
  draftKey: string;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  text: string;
  /** Nothing writes in the field but the person, whose input method is asked about on its own. */
  free: boolean;
  isComposing: () => boolean;
  /** Send is not taken for a moment. */
  holdSend: () => void;
}

/** Call it behind `useFieldFit`, which gives the field its height for the new words. */
export function useReturns({ draftKey, fieldRef, text, free, isComposing, holdSend }: Options): void {
  const isFree = useRef(free);
  const place = useRef<Place | null>(null);

  useLayoutEffect(() => {
    isFree.current = free;
  }, [free]);

  useEffect(
    () =>
      openField(draftKey, {
        isFree: () => isFree.current && !isComposing(),
        onReturn: (held, send) => {
          // A press that is on its way was meant for what was there, and would send this along.
          if (held.text !== '' || held.attachments.length > 0) holdSend();
          const { text: next } = refill(held, send);
          if (held.text === next) return;
          const field = fieldRef.current;
          // Safari moves the focus to a field whose selection is set.
          if (field === null || field !== document.activeElement) return;
          // Several can come back at once, and the field shows none of them before the last.
          const at = place.current?.text === held.text ? place.current : placeNow(field, held.text);
          place.current = { ...moved(at, held, send), text: next };
        },
      }),
    [draftKey, fieldRef, isComposing, holdSend],
  );

  // Behind the one above, so that what waited finds the field that opens.
  useEffect(() => {
    if (free) letIn(draftKey);
  }, [free, draftKey]);

  useLayoutEffect(() => {
    const field = fieldRef.current;
    const at = place.current;
    place.current = null;
    // Something else can have taken the field in the same moment, a queued message to edit.
    if (field === null || at === null || at.text !== text) return;
    field.setSelectionRange(at.start, at.end, at.direction);
    if (at.below !== null) field.scrollTop = field.scrollHeight - field.clientHeight - at.below;
  }, [fieldRef, text]);
}

/** Where the person is before it. What is not drawn yet will leave the caret at its end. */
function placeNow(field: HTMLTextAreaElement, text: string): Place {
  if (field.value !== text) {
    return { text, start: text.length, end: text.length, direction: 'none', below: 0 };
  }
  return {
    text,
    start: field.selectionStart,
    end: field.selectionEnd,
    direction: field.selectionDirection,
    below: field.scrollHeight - field.clientHeight - field.scrollTop,
  };
}

function moved(at: Place, held: Held, send: Sent): Place {
  const start = placeAfter(held, send, at.start);
  return {
    ...at,
    start,
    end: placeAfter(held, send, at.end),
    // In words that stay where they are, the field stays as it is scrolled.
    below: start === at.start ? null : at.below,
  };
}
