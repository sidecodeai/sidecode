/**
 * Fills the composer's field at a press and leaves the person in it, the caret behind the words. The
 * words are drawn within the press: a phone brings up its keys only for a focus that is given then.
 */
import type { RefObject } from 'react';
import { flushSync } from 'react-dom';

export function fillField(fieldRef: RefObject<HTMLTextAreaElement | null>, write: () => void): void {
  flushSync(write);
  const field = fieldRef.current;
  field?.focus();
  field?.setSelectionRange(field.value.length, field.value.length);
}
