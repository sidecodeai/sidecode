/**
 * What a draft holds once a send that was refused is back in it (`docs/DESIGN.md` § "The composer",
 * **What comes back never writes over anything**): behind what other refused sends brought back, in
 * front of whatever has been written since, and in the place of neither.
 *
 * The cases are in `fixtures/interface/composer.json`, under `refused` and `reason`.
 */
import { MAX_ATTACHMENTS, type AttachmentDraft, type DraftFile } from '../features/chat/attachments';

/** The words and the files of a draft, in the field or set aside. */
export interface Held {
  text: string;
  /** In the order they are sent. One that is still being read is not sent, so what would send it waits. */
  attachments: DraftFile[];
  /** The words refused sends brought back, which `text` begins with until somebody changes them; else null. */
  returned: string | null;
  /** The commands they brought back behind newer words, which begin a line of `text` until somebody changes them; else null. */
  returnedCommand: string | null;
  /** The files they brought back, of those that are still there. */
  returnedFiles: readonly DraftFile[];
}

/** What a send took from a draft. */
export interface Sent {
  text: string;
  attachments: readonly AttachmentDraft[];
  /** It was a slash command, which takes whatever stands behind it for its argument. */
  command?: true | undefined;
}

/** What a refused send hands back, and why it was refused; null where there is nothing to say of that. */
export interface RefusedSend extends Sent {
  reason: string | null;
}

/** Stands between two messages that came back, and between them and the words written since. */
const EMPTY_LINE = '\n\n';

const together = (...pieces: string[]): string => pieces.filter((piece) => piece !== '').join(EMPTY_LINE);

/** What came back and still is as it came, or nothing. */
function thereOf({ text, returned }: Held): string {
  if (returned === null) return '';
  return text === returned || text.startsWith(returned + EMPTY_LINE) ? returned : '';
}

const beginsALine = (text: string, words: string): boolean => `\n${text}`.includes(`\n${words}`);

/**
 * Whether these words in the draft instead would change what came back. Writing on right behind it does
 * not, though what comes back after that no longer knows where it ends. Nor does changing the newer words
 * in front of a command, which moves it.
 */
export const changesReturned = (
  { text, returned, returnedCommand }: Pick<Held, 'text' | 'returned' | 'returnedCommand'>,
  next: string,
): boolean =>
  (returned !== null && text.startsWith(returned) && !next.startsWith(returned)) ||
  (returnedCommand !== null && beginsALine(text, returnedCommand) && !beginsALine(next, returnedCommand));

/** Where the words begin that no refused send brought back. */
function restAt(held: Held): number {
  const there = thereOf(held);
  return there === '' ? 0 : Math.min(there.length + EMPTY_LINE.length, held.text.length);
}

/** The words no refused send brought back; blanks alone are none. */
function restOf(held: Held): string {
  const rest = held.text.slice(restAt(held));
  return rest.trim() === '' ? '' : rest;
}

/**
 * Whether a send goes behind the person's own words. A command does: in front of them it would be run
 * with them when what is in the field is sent.
 */
const goesLast = (held: Held, send: Sent): boolean => send.command === true && restOf(held) !== '';

/**
 * Whether a send goes in front of what came back before. A message does where that begins as a command:
 * behind it, it would be run for its argument.
 */
const goesFirst = (held: Held, send: Sent): boolean =>
  send.command !== true && thereOf(held).startsWith('/');

/** Whether a send had anything a draft could take back. An answer that was picked on its card had not. */
export const bringsNothing = ({ text, attachments }: Sent): boolean =>
  text === '' && attachments.length === 0;

/** Whether a send has more files than there is room for beside those of the draft. */
export const bringsTooMany = (held: Held, { attachments }: Sent): boolean =>
  held.attachments.length + attachments.length > MAX_ATTACHMENTS;

/** The words of a command that goes last, with those of the one it goes right behind. */
function commandsWith({ text, returnedCommand }: Held, send: Sent): string {
  const isLast = returnedCommand !== null && `\n${text}`.endsWith(`\n${returnedCommand}`);
  return isLast ? together(returnedCommand, send.text) : send.text;
}

/** The words with those of a send back among them. */
function wordsWith(held: Held, send: Sent): Pick<Held, 'text' | 'returned' | 'returnedCommand'> {
  const { returned, returnedCommand } = held;
  if (goesLast(held, send)) {
    return { text: together(held.text, send.text), returned, returnedCommand: commandsWith(held, send) };
  }
  const there = thereOf(held);
  const back = goesFirst(held, send) ? together(send.text, there) : together(there, send.text);
  return { text: together(back, restOf(held)), returned: back === '' ? null : back, returnedCommand };
}

/** What the draft holds with that back in it. */
export function refill(held: Held, send: Sent): Held {
  if (bringsNothing(send)) return held;
  const files = send.attachments.slice(0, Math.max(0, MAX_ATTACHMENTS - held.attachments.length));
  const cameBefore = held.attachments.filter((file) => held.returnedFiles.includes(file));
  const newer = held.attachments.filter((file) => !cameBefore.includes(file));
  return {
    ...wordsWith(held, send),
    attachments:
      thereOf(held) === '' ? [...files, ...held.attachments] : [...cameBefore, ...files, ...newer],
    returnedFiles: [...cameBefore, ...files],
  };
}

/** Where a place in the words is once the draft has taken this back: still at the same letter. */
export function placeAfter(held: Held, send: Sent, place: number): number {
  if (goesLast(held, send)) return place;
  const after = refill(held, send);
  const inRest = place >= restAt(held);
  if (!inRest && !goesFirst(held, send)) return place;
  const by = inRest
    ? restAt(after) - restAt(held)
    : thereOf(after).length - thereOf(held).length;
  return Math.min(place + by, after.text.length);
}
