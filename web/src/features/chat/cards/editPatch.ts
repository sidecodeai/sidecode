/**
 * The change an edit would make, drawn from what the tool was given. Claude
 * Code's own requests carry the old and the new words but no patch, and a
 * person deciding on an edit reads a change, not two strings in JSON. The patch
 * is written the way the device writes a finished edit's.
 */
import type { DiffInfo } from '../../../protocol/types';
import { isObject, type ToolInput } from './toolInput';

interface Change {
  before: string[];
  after: string[];
}

/**
 * What a change is made of, by the names the agents give it: several changes, the old words and the
 * new ones, or a whole new text. The first of these an input has is the one its patch says.
 */
const MADE_OF: readonly (readonly string[])[] = [
  ['edits'],
  ['old_string', 'new_string'],
  ['oldText', 'newText'],
  ['content'],
  ['Content'],
];

const madeOf = (input: ToolInput): readonly string[] =>
  MADE_OF.find((fields) => fields.some((field) => input[field] != null)) ?? [];

const editsIn = ({ edits }: ToolInput): unknown[] => (Array.isArray(edits) ? edits : []);

/** Whether the patch of a change says all there is in a field of the input. */
export function patchSays(field: string, input: ToolInput): boolean {
  if (!madeOf(input).includes(field)) return false;
  return field !== 'edits' || editsIn(input).every(isNoMoreThanWords);
}

/** An edit among several with nothing to it but its words, and whether they are changed everywhere. */
const isNoMoreThanWords = (edit: unknown): boolean =>
  isObject(edit) &&
  Object.entries(edit).every(
    ([field, value]) => madeOf(edit).includes(field) || (field === 'replace_all' && typeof value === 'boolean'),
  );

/** Whether words are changed wherever the file has them, of which a patch shows one place. */
export const changesEveryMatch = (input: ToolInput): boolean =>
  [input, ...editsIn(input)].some((edit) => isObject(edit) && edit.replace_all === true);

/** The patch of an edit or a new file; null when the input holds neither. */
export function editPatch(path: string, input: ToolInput, cut: boolean): DiffInfo | null {
  const changes = changesOf(input);
  if (changes === null || changes.length === 0) return null;
  const hunks = changes.map(hunk);
  const count = (sign: string): number =>
    hunks.flat().filter((line) => line.startsWith(sign)).length;
  return {
    path,
    additions: count('+'),
    deletions: count('-'),
    patch: [`--- a/${path}`, `+++ b/${path}`, ...hunks.flat(), ''].join('\n'),
    ...(cut ? { patch_truncated: true } : {}),
  };
}

function changesOf(input: ToolInput): Change[] | null {
  const [first, second] = madeOf(input);
  if (first === undefined) return null;
  if (first !== 'edits') return whole([second === undefined ? change('', input[first]) : changedWords(input)]);
  return whole(editsIn(input).map(changedWords));
}

/** The old words and the new of one edit, unless a part of it was cut off or is not what it looks like. */
function changedWords(edit: unknown): Change | null {
  if (!isObject(edit)) return null;
  const [before, after] = madeOf(edit);
  return before === undefined || after === undefined ? null : change(edit[before], edit[after]);
}

/** A change of which a part is missing would pass for all of it, so then there is none to draw. */
const whole = (changes: (Change | null)[]): Change[] | null =>
  changes.every((one) => one !== null) ? changes : null;

const change = (before: unknown, after: unknown): Change | null =>
  typeof before === 'string' && typeof after === 'string'
    ? { before: linesOf(before), after: linesOf(after) }
    : null;

/** The lines of a text; the break that ends the last one starts no line of its own. */
function linesOf(text: string): string[] {
  if (text === '') return [];
  return text.replace(/\n$/, '').split('\n');
}

/** One change as a hunk, the lines both sides share at its two ends as context. */
function hunk({ before, after }: Change): string[] {
  const shared = Math.min(before.length, after.length);
  let head = 0;
  while (head < shared && before[head] === after[head]) head += 1;
  let tail = 0;
  while (tail < shared - head && before.at(-1 - tail) === after.at(-1 - tail)) tail += 1;
  return [
    `@@ -${range(before)} +${range(after)} @@`,
    ...before.slice(0, head).map((line) => ` ${line}`),
    ...before.slice(head, before.length - tail).map((line) => `-${line}`),
    ...after.slice(head, after.length - tail).map((line) => `+${line}`),
    ...before.slice(before.length - tail).map((line) => ` ${line}`),
  ];
}

const range = (lines: string[]): string => (lines.length === 0 ? '0,0' : `1,${lines.length}`);
