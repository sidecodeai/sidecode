/**
 * The inputs of a conversation, walked with the Up and Down keys or picked from a list
 * (`docs/DESIGN.md` § "The composer", **Up and Down walk through what was sent**). Pure: the walk is a
 * part of the draft it began in (`stores/drafts.ts`).
 *
 * The cases are in `fixtures/interface/input-history.json`.
 */
import type { QueuedMessage, Trigger, UserMessageEvent } from '../protocol/types';
import type { TimelineState } from './timeline';

/** Something the person sent into the conversation, by whichever way. */
export interface PastInput {
  /** Its message's, which is also its id in the queue. */
  readonly id: string;
  readonly text: string;
}

/** Where somebody is who walks through them. */
export interface InputWalk {
  /** The id of the input the field shows. */
  readonly at: string;
  /** What the walk last put into the field. Other words there are a change to it. */
  readonly shown: string;
  /** What was being written before the walk, which waits at its end. */
  readonly draft: string;
  /** The inputs that were changed on the way, by their ids. */
  readonly written: ReadonlyMap<string, string>;
}

/** The words of a field, and the walk that is under way in it, if one is. */
export interface WalkedField {
  readonly text: string;
  readonly walk: InputWalk | null;
}

const isBlank = (text: string): boolean => text.trim() === '';

/* ------------------------------------------------------ what is an input */

/** Everything but what another agent wrote, and what the device did at the end of a limit (A35). */
const TYPED: ReadonlySet<Trigger> = new Set(['remote', 'terminal', 'queue']);

/** The inputs among the messages of a conversation and what waits in its line, oldest first. */
export function pastInputs(
  messages: readonly (PastInput & Pick<UserMessageEvent, 'source'>)[],
  queue: readonly Pick<QueuedMessage, 'id' | 'text'>[],
): PastInput[] {
  const sent = messages.filter(({ source, text }) => TYPED.has(source) && !isBlank(text));
  const known = new Set(sent.map(({ id }) => id));
  const waiting = queue.filter(({ id, text }) => !known.has(id) && !isBlank(text));
  return [...sent, ...waiting].map(({ id, text }) => ({ id, text }));
}

/** Those of a conversation as this app holds it. One nobody confirmed yet counts, and what a sub-agent was told does not. */
export function inputsOf({
  timeline,
  queue,
}: {
  readonly timeline: TimelineState;
  readonly queue: readonly QueuedMessage[];
}): PastInput[] {
  const confirmed = timeline.order.flatMap((key) => {
    const item = timeline.items[key];
    if (item?.event.kind !== 'user_message' || item.parentBlockId !== null) return [];
    return [{ id: key, text: item.event.text, source: item.event.source }];
  });
  const sent = timeline.optimistic
    .filter(({ id }) => timeline.items[id] === undefined)
    .map(({ id, text }) => ({ id, text, source: 'remote' as const }));
  return pastInputs([...confirmed, ...sent], queue);
}

/* ------------------------------------------------------- whose key it is */

/** What a press of Up or Down goes by. */
export interface Caret {
  /** The field holds an input exactly as the walk put it there. */
  readonly shown: boolean;
  /** It stands on the first, on the last line as they are drawn. Asked for last, as only a layout knows. */
  readonly first: boolean;
  readonly last: boolean;
  /** It stands behind the last letter. */
  readonly end: boolean;
  readonly selected: boolean;
  /** Another key is held. */
  readonly modified: boolean;
}

/** Whether the key is the history's. Otherwise it moves the caret, as it does in any field. */
export function goesToHistory(key: 'up' | 'down', caret: Caret): boolean {
  if (caret.selected || caret.modified) return false;
  if (key === 'down') return caret.last;
  return (caret.shown && caret.end) || caret.first;
}

/* -------------------------------------------------------------- the walk */

/** Whether the field holds an input that nobody has changed since the walk put it there. */
export const showsPastInput = ({ text, walk }: WalkedField): boolean => walk?.shown === text;

/** The draft that waits behind the walk, unless there is nothing in it. */
export const waitingDraft = ({ walk }: WalkedField): string | null =>
  walk === null || isBlank(walk.draft) ? null : walk.draft;

/** The place of the field among the inputs. The draft is behind them all, and so is a field that was emptied. */
function placeOf({ text, walk }: WalkedField, inputs: readonly PastInput[]): number {
  const at = walk === null || isBlank(text) ? -1 : inputs.findIndex(({ id }) => id === walk.at);
  return at === -1 ? inputs.length : at;
}

/** What was written on the way, with what the field holds now if that was changed. */
function writtenBy({ text, walk }: WalkedField): InputWalk['written'] {
  if (walk === null) return new Map();
  if (text === walk.shown || isBlank(text)) return walk.written;
  return new Map(walk.written).set(walk.at, text);
}

/** The field with this input in it, a step of the walk or one that was picked from the list. */
export function stepTo(field: WalkedField, { id, text }: PastInput): WalkedField {
  const written = writtenBy(field);
  const shown = written.get(id) ?? text;
  return { text: shown, walk: { at: id, shown, draft: field.walk?.draft ?? field.text, written } };
}

/**
 * Up. The same words twice in a row are one step. The field stays as it is where nothing is older, and
 * the key is not the history's (null) where there was nothing to begin a walk with.
 */
export function olderInput(field: WalkedField, inputs: readonly PastInput[]): WalkedField | null {
  const place = placeOf(field, inputs);
  const here = inputs[place]?.text;
  const older = inputs.slice(0, place).findLast(({ text }) => text !== here);
  if (older !== undefined) return stepTo(field, older);
  return field.walk === null ? null : field;
}

/** Down. Behind the newest the draft is back, and the walk is over; without one the key is not the history's. */
export function newerInput(field: WalkedField, inputs: readonly PastInput[]): WalkedField | null {
  if (field.walk === null) return null;
  const place = placeOf(field, inputs);
  const here = inputs[place]?.text;
  const newer = inputs.slice(place + 1).find(({ text }) => text !== here);
  return newer === undefined ? draftBack(field) : stepTo(field, newer);
}

/** The field once the walk is over for good: with the draft, or empty where there was none. */
export const draftBack = ({ walk }: WalkedField): WalkedField => ({ text: walk?.draft ?? '', walk: null });

/** The field once something else ends the walk: the draft, and behind it the input that was changed last. */
export function walkEnded(field: WalkedField): WalkedField {
  const { text, walk } = field;
  if (walk === null) return field;
  if (text === walk.shown || isBlank(text)) return draftBack(field);
  return { text: isBlank(walk.draft) ? text : `${walk.draft}\n\n${text}`, walk: null };
}
