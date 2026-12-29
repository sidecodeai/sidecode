/**
 * A change as the files it is to, for a card each (`DiffView.tsx`). However
 * many there are, a device sends one patch for the step and one count.
 */
import { splitFolder, tildePath } from '../../../lib/format';
import type { DiffInfo } from '../../../protocol/types';
import { countOf, filePatches, MOVED_TO, splitUndrawn, type FilePatch, type LineCount } from './patchLines';

export interface ChangedFile extends FilePatch {
  readonly path: string;
  /** Where one of several is, since two of them can have the same name. */
  readonly folder: string;
  /** Where the file goes, if the change moves it. */
  readonly movedTo?: string;
  /** Undefined for the file a patch was cut in: how much of it is missing, nobody here knows. */
  readonly count: LineCount | undefined;
  /** Files the lines are of as well, from a device that does not say where each of them begins. */
  readonly others: number;
}

/**
 * What a cut leaves of the names of a file that lost all its lines. Read as
 * lines they would be a change to the file before.
 */
const NAMES_ALONE = /\n(?:-{1,3}|--- .*(?:\n(?:\+{1,3}|\+{3} .*(?:\n@)?))?)\n?(?=(?:\n…\[truncated\])?$)/;

/** `others` is how many files the step is about besides the one `diff` names. */
export function changedFiles(diff: DiffInfo, others: number): ChangedFile[] {
  const { patch, patch_truncated: cut } = diff;
  if (!patch) return [];
  const files = filePatches(cut && others > 0 ? patch.replace(NAMES_ALONE, '') : patch);
  const [first] = files;
  const root = rootOf(diff.path, first?.path);
  if (first && files.length === 1 && (others === 0 || first.path === undefined)) {
    const file = cut || others > 0 ? first : withMove(first, root);
    return [{ ...file, path: diff.path, folder: '', count: diff, others }];
  }
  return files.map((file, index) => {
    const path = file.path ?? diff.path;
    const named = { path, folder: folderOf(path), others: 0 };
    if (cut && index === files.length - 1) return { ...file, ...named, count: undefined };
    return { ...withMove(file, root), ...named, count: countOf(file.lines) };
  });
}

export interface AskedChange {
  readonly files: ChangedFile[];
  /** What of the patch no card of a file shows, as it came. Empty where the cards have it all. */
  readonly unread: string;
}

/** The same for a person who decides on it, and has to know of what cannot be drawn as well. */
export function askedChange(diff: DiffInfo, others: number): AskedChange {
  const { patch = '' } = diff;
  const { text, undrawn } = splitUndrawn(patch);
  const files = changedFiles({ ...diff, patch: text }, others);
  return { files, unread: files.length === 0 ? patch : undrawn };
}

/**
 * Where a file goes, taken from the end of its lines. It stays a line where the
 * patch was cut, since half a path is another place, and among the lines of
 * several files, which do not say whose it is.
 */
function withMove(file: FilePatch, root: string): FilePatch & Pick<ChangedFile, 'movedTo'> {
  const last = file.lines.at(-1);
  if (last?.kind !== 'moved') return file;
  const path = last.text.slice(MOVED_TO.length);
  const movedTo = root !== '' && path.startsWith(root) ? path.slice(root.length) : tildePath(path);
  return { ...file, lines: file.lines.slice(0, -1), movedTo };
}

/** The folder that names in the patch start from: what the device's path of the first file has before its name. */
const rootOf = (path: string, name: string | undefined): string =>
  name !== undefined && path.endsWith(`/${name}`) ? path.slice(0, -name.length) : '';

const folderOf = (path: string): string => splitFolder(tildePath(path))[0].replace(/(.)\/$/, '$1');
