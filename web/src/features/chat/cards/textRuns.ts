/**
 * Text as it really is, for a person deciding on it. A character that draws
 * nothing, or that turns the words around it, can make a command read as
 * something it is not, so each one is drawn as its code point.
 */

export interface TextRun {
  text: string;
  /** `text` is the name of a character that would not have been seen. */
  hidden: boolean;
}

/** Characters inside an emoji that hold it together, and the line breaks and tabs a page draws. */
const SEEN =
  /(?:[0-9#*]\uFE0F?\u20E3|\p{ExtPict}(?:\uFE0F|\p{EMod})?(?:\u200D\p{ExtPict}(?:\uFE0F|\p{EMod})?)*|\r\n|[\n\t])/u;

/** Controls, format characters, line separators, broken halves, blanks and spaces that are not a space. */
const HIDDEN = /([\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}\p{DI}\u2800]|(?! )\p{Zs})/u;

const PARTS = new RegExp(`${SEEN.source}|${HIDDEN.source}`, 'gu');

/** The text in the order it is written, its unseen characters apart from the rest. */
export function textRuns(text: string): TextRun[] {
  const runs: TextRun[] = [];
  let start = 0;
  for (const part of text.matchAll(PARTS)) {
    const unseen = part[1];
    if (unseen === undefined) continue;
    if (part.index > start) runs.push({ text: text.slice(start, part.index), hidden: false });
    runs.push({ text: codePoint(unseen), hidden: true });
    start = part.index + unseen.length;
  }
  if (start < text.length) runs.push({ text: text.slice(start), hidden: false });
  return runs;
}

function codePoint(character: string): string {
  const hex = (character.codePointAt(0) ?? 0).toString(16).toUpperCase();
  return `U+${hex.padStart(4, '0')}`;
}
