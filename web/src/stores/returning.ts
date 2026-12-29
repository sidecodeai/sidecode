/**
 * Refused sends on their way back into a draft whose field is being written in.
 *
 * An input method that composes loses what it composes when the field's words change under it, and a
 * dictation writes no further than the draft it began on. So what comes back meanwhile waits here, in
 * the order it came, until the field is free, until the person sends or sets aside what is in it, or
 * until they leave the page.
 */
import type { Held, RefusedSend, Sent } from './returned';

/** The field of a draft while it is on screen. */
export interface OpenField {
  /** False while something other than the person's keys is writing in it. */
  isFree: () => boolean;
  /** The draft in it is about to take this back. The field still shows what it held. */
  onReturn: (held: Held, send: Sent) => void;
}

interface Waiting {
  readonly send: RefusedSend;
  readonly land: (send: RefusedSend) => void;
}

/** Neither is state: nothing draws from them. */
const fields = new Map<string, OpenField>();
const waiting = new Map<string, readonly Waiting[]>();

/** Registers the field that is on screen for a draft; the function returned takes it away again. */
export function openField(key: string, field: OpenField): () => void {
  fields.set(key, field);
  return () => {
    if (fields.get(key) === field) fields.delete(key);
    // Once a dictation that leaves with the page has taken its unfinished words out of the draft.
    queueMicrotask(() => letIn(key));
  };
}

export const fieldOf = (key: string): OpenField | undefined => fields.get(key);

const isFree = (key: string): boolean => fields.get(key)?.isFree() ?? true;

/** Lands what a send took, or keeps it until the field is free. */
export function comeBack(key: string, one: Waiting): void {
  const before = waiting.get(key) ?? [];
  if (before.length === 0 && isFree(key)) one.land(one.send);
  else waiting.set(key, [...before, one]);
}

/** The field may be free by now: what waited goes in if it is. */
export function letIn(key: string): void {
  if (isFree(key)) letAllIn(key);
}

/** What waited goes in, whatever the field is doing. */
export function letAllIn(key: string): void {
  const all = waiting.get(key) ?? [];
  waiting.delete(key);
  for (const { send, land } of all) land(send);
}

/** Why some of them were refused is over, so nothing is said of it when they go in. */
export function forgetWaiting(isOver: (reason: string, key: string) => boolean): void {
  for (const [key, all] of waiting) {
    waiting.set(
      key,
      all.map(({ send, land }) => {
        const over = send.reason !== null && isOver(send.reason, key);
        return { send: over ? { ...send, reason: null } : send, land };
      }),
    );
  }
}

/** Sign-out: what still waits belongs to an account that has left. */
export const dropWaiting = (): void => waiting.clear();
