/** A change as the files it is to: a device sends one patch and one count, however many there are. */
import { changedFiles, type ChangedFile } from '../../../src/features/chat/blocks/changedFiles';
import type { DiffInfo } from '../../../src/protocol/types';
import { threeFiles } from '../../threeFiles';

interface Question {
  readonly name: string;
  readonly diff: DiffInfo;
  /** How many files the step is about besides the one `diff` names. */
  readonly others: number;
}

const CUT = '\n…[truncated]';
const EDIT = '@@ -1 +1 @@\n-a\n+b\n';
const NO_LINES = '@@ -0,0 +0,0 @@\n';
const MOVE = '\n\nMoved to: /Users/me/dev/web/src/lib/time.ts\n';

const made = (path: string, lines: string): string => `--- /dev/null\n+++ b/${path}\n${lines}`;
const changed = (path: string, lines: string): string => `--- a/${path}\n+++ b/${path}\n${lines}`;
const gone = (path: string, lines: string): string => `--- a/${path}\n+++ /dev/null\n${lines}`;

const CLOCK = '/Users/me/dev/web/src/clock.ts';

/** A change to that one file, with a count that is the device's and nobody else's. */
const one = (name: string, patch: string, more: Partial<DiffInfo> = {}): Question => ({
  name,
  diff: { path: CLOCK, additions: 9, deletions: 4, patch, ...more },
  others: 0,
});

const cut = (patch: string): Pick<DiffInfo, 'patch' | 'patch_truncated'> => ({ patch, patch_truncated: true });

/** The three files, cut right before the first `words` of the patch. */
const cutBefore = (words: string, mark = CUT): DiffInfo => ({
  ...threeFiles,
  ...cut(threeFiles.patch.slice(0, threeFiles.patch.indexOf(words)) + mark),
});

const ofOne = [
  one('one file that the patch does not name is counted by the device', EDIT),
  one('one file that the patch names is called what the device calls it', changed('src/clock.ts', EDIT)),
  one('one file whose patch was cut is counted by the device, too, and keeps every line', '', cut(`@@ -1,2 +0,0 @@\n-a\n--- b${CUT}`)),
  { name: 'no patch, which a brief page leaves out', diff: { path: CLOCK, additions: 9, deletions: 4, patch_truncated: true }, others: 0 },
  one('a file that is new, and empty', made('src/clock.ts', NO_LINES), { additions: 0, deletions: 0 }),
  one('a file that goes', gone('src/clock.ts', '@@ -1 +0,0 @@\n-a\n')),
  one('a file that is written whole may have been there, and is not called new', changed('src/clock.ts', '@@ -0,0 +1 @@\n+a\n')),
];

const moved = [
  one('a file that is moved, in the project', `${changed('src/clock.ts', EDIT)}${MOVE}`),
  one('a file that is moved, and nothing says which folder the project is in', `${EDIT}${MOVE}`),
  one('a page that says where something was moved', '@@ -1,4 +1,4 @@\n-a\n+b\n \n \n Moved to: /docs/new.md\n'),
  one('half a path is no place to go to', '', cut(`${changed('src/clock.ts', EDIT)}\n\nMoved to: /Users/me/dev${CUT}`)),
];

const FOUR_PLACES = ['index.ts', 'a/index.ts', '/etc/hosts', '/Users/me/notes/to do.md'];

const ofSeveral: readonly Question[] = [
  { name: 'three files, each with its lines and its count', diff: threeFiles, others: 2 },
  {
    name: 'where each of them is, in the project and out of it',
    diff: {
      path: '/dev/index.ts',
      additions: 4,
      deletions: 0,
      patch: FOUR_PLACES.map((path) => made(path, '@@ -0,0 +1,1 @@\n+x\n')).join(''),
    },
    others: 3,
  },
  {
    name: 'a file with no line is there all the same',
    diff: {
      path: '/dev/pkg/__init__.py',
      additions: 1,
      deletions: 1,
      patch: made('pkg/__init__.py', NO_LINES) + changed('a.py', EDIT),
    },
    others: 1,
  },
  {
    name: 'two of three files are moved, one of them without a change',
    diff: {
      path: '/Users/me/dev/web/a.py',
      additions: 2,
      deletions: 2,
      patch: [changed('a.py', EDIT), changed('src/clock.ts', EDIT), MOVE, changed('src/watch.ts', NO_LINES), MOVE.replace('time', 'watch')].join(''),
    },
    others: 2,
  },
];

const together: readonly Question[] = [
  {
    name: 'two files from a device that does not say where the second begins',
    diff: { path: 'src/a.py', additions: 2, deletions: 2, patch: `${EDIT}@@ -1 +1 @@\n-c\n+d\n` },
    others: 1,
  },
  {
    name: 'nor does it say which of them is moved',
    diff: { path: 'src/a.py', additions: 2, deletions: 2, patch: `${EDIT}@@ -1 +1 @@\n-c\n+d\n\n\nMoved to: /dev/c.py` },
    others: 1,
  },
];

const cutShort: readonly Question[] = [
  { name: 'cut in the lines of the second file: nobody knows its count', diff: cutBefore('later = (ms'), others: 2 },
  { name: "cut in the lines of the first file: the device's count is of all three", diff: cutBefore('"^6.0.0"'), others: 2 },
  { name: 'cut in the first name of the third file, which is no line of the second', diff: cutBefore('db/seed.sql'), others: 2 },
  { name: 'cut in the second name of the third file', diff: cutBefore('/dev/null\n@@ -1,2'), others: 2 },
  { name: 'cut right behind the names of the third file', diff: cutBefore(' -1,2 +0,0'), others: 2 },
  { name: 'cut in the names of a file, and no line says so', diff: cutBefore('/dev/null\n@@ -1,2', ''), others: 2 },
];

export const files: readonly Question[] = [...ofOne, ...moved, ...ofSeveral, ...together, ...cutShort];

export const filesOf = ({ diff, others }: Question): object => ({
  files: changedFiles(diff, others).map(fileOf),
});

export const fileOf = (file: ChangedFile): object => ({
  path: file.path,
  folder: file.folder,
  fate: file.fate,
  movedTo: file.movedTo,
  count: file.count && { additions: file.count.additions, deletions: file.count.deletions },
  others: file.others || undefined,
  lines: file.lines,
});
