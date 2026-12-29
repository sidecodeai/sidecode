import type { DiffInfo } from '../../../protocol/types';

/** The lines of a unified patch, told apart by what they are. */
export interface PatchLine {
  /** `gap` is what a patch leaves out between two places; `file` begins another file, and `moved` ends one. */
  readonly kind: 'add' | 'del' | 'same' | 'gap' | 'file' | 'moved';
  /** Without the sign in front. A gap may name what the next place is in. */
  readonly text: string;
  /** Of a `file` line. */
  readonly fate?: FileFate;
}

/** What becomes of a file that is on one side of the change only. The other has `/dev/null` for its name. */
export type FileFate = 'new' | 'deleted';

/** What a patch does to one file. */
export interface FilePatch {
  /** As the patch has it, or undefined where it goes without: the patch of a single file may. */
  readonly path: string | undefined;
  readonly fate: FileFate | undefined;
  readonly lines: readonly PatchLine[];
}

/** `@@ -1,3 +1,4 @@ class A`, or only `@@ class A` in a patch that is still being written. */
const HUNK = /^@@+(?: .*? @@+(?= |$))?(?: (.*))?$/;
/** The last line of a file that is moved, below two empty ones, with the path it goes to (PROTOCOL.md 5.5). */
export const MOVED_TO = 'Moved to: ';
const ABOUT_THE_FILE = /^(diff |index |new file |deleted file |old mode |new mode |similarity |rename |Binary files )/;

export function patchLines(patch: string): PatchLine[] {
  const source = patch.replace(/\n$/, '').split('\n');
  const hasHunks = source.some((line) => HUNK.test(line));
  const lines: PatchLine[] = [];
  for (let i = 0; i < source.length; i += 1) {
    const [line = '', next = '', third = ''] = source.slice(i, i + 3);
    // Both names of a file come right before its first hunk. Anywhere else a
    // line of dashes is a line that was removed, a comment of SQL for one.
    if (line.startsWith('--- ') && next.startsWith('+++ ') && (!hasHunks || HUNK.test(third))) {
      lines.push(fileLine(pathOf(line), pathOf(next)));
      i += 1;
    } else if (line === '' && next === '' && third.startsWith(MOVED_TO)) {
      lines.push({ kind: 'moved', text: third });
      i += 2;
    } else if (HUNK.test(line)) {
      lines.push({ kind: 'gap', text: HUNK.exec(line)?.[1] ?? '' });
    } else if (line.startsWith('+')) {
      lines.push({ kind: 'add', text: line.slice(1) });
    } else if (line.startsWith('-')) {
      lines.push({ kind: 'del', text: line.slice(1) });
    } else if (!line.startsWith('\\') && !ABOUT_THE_FILE.test(line)) {
      lines.push({ kind: 'same', text: line.startsWith(' ') ? line.slice(1) : line });
    }
  }
  return lines;
}

/** Where a file begins, by its name after the change or, once it is gone, before it. */
function fileLine(before: string | undefined, after: string | undefined): PatchLine {
  const text = after ?? before ?? '';
  if (before === undefined) return { kind: 'file', text, fate: 'new' };
  if (after === undefined) return { kind: 'file', text, fate: 'deleted' };
  return { kind: 'file', text };
}

/** The path a file has on this side of the change, or undefined where it does not exist there. */
function pathOf(heading: string): string | undefined {
  const path = heading.slice(4).split('\t', 1)[0]?.replace(/^[ab]\//, '');
  return path === '/dev/null' ? undefined : path;
}

/** What there is to draw of a patch, and what it says besides of a change that no line shows. */
export interface SplitPatch {
  readonly text: string;
  /** As it came, but for the empty lines at its end. */
  readonly undrawn: string;
}

/** What a patch has instead of lines where a file is no text. */
const NO_TEXT = /^(?:Binary files |GIT binary patch)/;
/** What git's heading says of a file that the card of its lines does not. */
const LEFT_OUT = /^(?:old mode |new mode |rename |copy |new file mode (?!100644\b))/;

/**
 * A file changes without a line to show for it where it is no text, is empty, only moves, or only has
 * another mode. All there is of it then is git's heading, which is given whole. Where lines of the file
 * stand under that, only what their card leaves out is given: another mode, which can let a script run,
 * and the name the file had.
 */
export function splitUndrawn(patch: string): SplitPatch {
  const source = patch.split('\n');
  const text: (readonly string[])[] = [];
  const undrawn: (readonly string[])[] = [];
  let at = 0;
  while (at < source.length) {
    const lines = stretchAt(source, at);
    const [first = ''] = lines;
    at += lines.length;
    if (first.startsWith('diff ')) undrawn.push(isLine(source[at]) ? besideLines(lines) : lines);
    else (NO_TEXT.test(first) ? undrawn : text).push(lines);
  }
  return { text: text.flat().join('\n'), undrawn: withoutEnd(undrawn.flat()).join('\n') };
}

/** The line at a place with what belongs to it: git's heading of a file, or a file in letters. */
function stretchAt(source: readonly string[], at: number): readonly string[] {
  const first = source[at] ?? '';
  let end = at + 1;
  while (end < source.length && goesOn(first, source[end] ?? '', source[end + 1])) end += 1;
  return source.slice(at, end);
}

/** All that git says in a heading begins with a small letter, and no line of a file does: each has a sign. */
function goesOn(first: string, line: string, next: string | undefined): boolean {
  if (first.startsWith('diff ')) return /^[a-z]/.test(line) && !line.startsWith('diff ');
  return first.startsWith('GIT binary patch') && !beginsFile(line, next);
}

const beginsFile = (line: string, next = ''): boolean =>
  line.startsWith('diff ') || HUNK.test(line) || (line.startsWith('--- ') && next.startsWith('+++ '));

/** A name of a file, the place of a hunk, or a line with its sign. */
const isLine = (line = ''): boolean => /^(?:[-+ ]|@@)/.test(line);

function besideLines([named = '', ...heading]: readonly string[]): string[] {
  const leftOut = heading.filter((line) => LEFT_OUT.test(line));
  return leftOut.length === 0 ? [] : [named, ...leftOut];
}

const withoutEnd = (lines: readonly string[]): readonly string[] =>
  lines.slice(0, lines.findLastIndex((line) => line !== '') + 1);

/** The files of a patch, in its order, each with the lines there are to draw of it. */
export function filePatches(patch: string): FilePatch[] {
  const files: FilePatch[] = [];
  let lines: PatchLine[] | undefined;
  for (const line of patchLines(patch)) {
    const named = line.kind === 'file';
    if (named || lines === undefined) {
      lines = [];
      files.push({ path: named ? line.text : undefined, fate: line.fate, lines });
    }
    // Where a file begins needs no mark, unless it says what it is in.
    const bare = line.kind === 'gap' && line.text === '' && lines.length === 0;
    if (!named && !bare) lines.push(line);
  }
  return files;
}

/** The lines of every file in one, under a heading that names the first of them. */
export function drawnLines(patch: string): PatchLine[] {
  const [first, ...others] = filePatches(patch);
  return [
    ...(first?.lines ?? []),
    ...others.flatMap(({ path = '', lines }): PatchLine[] => [{ kind: 'file', text: path }, ...lines]),
  ];
}

/** How many lines were added and how many taken away. */
export type LineCount = Pick<DiffInfo, 'additions' | 'deletions'>;

export const countOf = (lines: readonly PatchLine[]): LineCount => ({
  additions: lines.filter(({ kind }) => kind === 'add').length,
  deletions: lines.filter(({ kind }) => kind === 'del').length,
});

export const inShort = ({ additions, deletions }: LineCount): string => `+${additions} −${deletions}`;
