/** A change a person is asked about: its files, and what of the patch none of their cards shows. */
import { askedChange } from '../../../src/features/chat/blocks/changedFiles';
import type { DiffInfo } from '../../../src/protocol/types';
import { fileOf } from './files';

interface Question {
  readonly name: string;
  readonly diff: DiffInfo;
  /** How many files the request is about besides the one `diff` names. */
  readonly others: number;
}

const PLUS = '@@ -0,0 +1 @@\n+x\n';
const textFile = (path: string): string => `--- a/${path}\n+++ b/${path}\n${PLUS}`;
const BINARY = 'Binary files a/web/logo.png and b/web/logo.png differ\n';

/** Git's heading of a new picture, and the picture in letters. Behind it stands the same for the way back. */
const HEADING = 'diff --git a/web/logo.png b/web/logo.png\nnew file mode 100644\nindex 0000000..5e2f3a1\n';
const ENCODED = 'GIT binary patch\nliteral 5\nMcmYdfN=N_#02}K7`v3p{\n\nliteral 0\nHcmV?d00001\n\n';

/** Of as many files as it says, the first of which is `server/a.py`. */
const change = (name: string, patch: string, files: number, more: Partial<DiffInfo> = {}): Question => ({
  name,
  diff: { path: 'server/a.py', additions: 1, deletions: 0, patch, ...more },
  others: files - 1,
});
const TWO = { additions: 2 };

/** Of one file, and of no line anybody could read. */
const alone = (name: string, patch: string, path = 'web/logo.png'): Question => ({
  name,
  diff: { path: `/Users/me/dev/orbit/${path}`, additions: 0, deletions: 0, patch },
  others: 0,
});

const amongText = [
  change('files of text alone leave nothing unread', textFile('server/a.py') + textFile('web/b.py'), 2, TWO),
  change('a binary file between two of text is no file and no line of theirs', textFile('server/a.py') + BINARY + textFile('web/b.py'), 3, TWO),
  change('a binary file that the title does not count', textFile('server/a.py') + BINARY, 1),
  change(
    'a binary file that is new, and one that goes, both before the file of text',
    `Binary files /dev/null and b/new.png differ\nBinary files a/old.png and /dev/null differ\n${textFile('server/a.py')}`,
    3,
  ),
  change('what nobody would see in the name of one is left in it', `${textFile('server/a.py')}Binary files a/gnp\u202e.sh and b/gnp\u202e.sh differ\n`, 2),
];

const encoded = [
  change(
    'a binary file in letters goes with the heading that names it, up to the next file',
    `${textFile('server/a.py')}${HEADING}${ENCODED}diff --git a/web/b.py b/web/b.py\n${textFile('web/b.py')}`,
    3,
    TWO,
  ),
  change('the next file may begin without a heading', textFile('server/a.py') + HEADING + ENCODED + textFile('web/b.py'), 3, TWO),
  change('one without a heading takes none from the file before it', `diff --git a/server/a.py b/server/a.py\n${textFile('server/a.py')}${ENCODED}`, 2),
  change('one the patch was cut in', `${textFile('server/a.py')}${HEADING}${ENCODED.slice(0, 40)}\n…[truncated]`, 2, { patch_truncated: true }),
];

const heading = (from: string, to: string, ...says: string[]): string =>
  [`diff --git a/${from} b/${to}`, ...says, ''].join('\n');

const MODES = ['old mode 100644', 'new mode 100755'];
/** What git has over a script that is made to be one that runs, and nothing under it. */
const MAY_RUN = heading('run.sh', 'run.sh', ...MODES);
const MOVED = heading('old.md', 'new.md', 'similarity index 100%', 'rename from old.md', 'rename to new.md');
const COPIED = heading('a.md', 'b.md', 'similarity index 100%', 'copy from a.md', 'copy to b.md');
const EMPTY = heading('web/__init__.py', 'web/__init__.py', 'new file mode 100644', 'index 0000000..e69de29');

const withoutLines = [
  change('a file that has only its mode changed, between two of text', textFile('server/a.py') + MAY_RUN + textFile('web/b.py'), 3, TWO),
  change('a file that is only moved', textFile('server/a.py') + MOVED, 2),
  change('a file that is only copied', textFile('server/a.py') + COPIED, 2),
  change('an empty file, of which git has no lines', textFile('server/a.py') + EMPTY, 2),
  change('two files, each with a heading of its own', textFile('server/a.py') + MOVED + MAY_RUN, 3),
  change(
    'a binary file that has its mode changed as well',
    `${textFile('server/a.py')}${heading('run.sh', 'run.sh', ...MODES, 'index 1..2')}Binary files a/run.sh and b/run.sh differ\n`,
    2,
  ),
  change('a heading the patch was cut in', `${textFile('server/a.py')}${heading('run.sh', 'run.sh', 'old mode 100644')}…[truncated]`, 2, {
    patch_truncated: true,
  }),
];

/** A file with a heading and a line, after another. */
const headed = (name: string, from: string, to: string, ...says: string[]): Question =>
  change(name, `${textFile('server/a.py')}${heading(from, to, ...says)}--- a/${from}\n+++ b/${to}\n${PLUS}`, 2, TWO);

/** The same of one that is new, which has no name on the other side. */
const made = (name: string, path: string, mode: string): Question =>
  change(name, `${textFile('server/a.py')}${heading(path, path, `new file mode ${mode}`)}--- /dev/null\n+++ b/${path}\n${PLUS}`, 2, TWO);

const besideLines = [
  headed('a heading that says no more than the card', 'web/b.py', 'web/b.py', 'index 1..2 100644'),
  headed('a file that has its mode changed beside its lines', 'run.sh', 'run.sh', ...MODES, 'index 1..2'),
  headed('a file that is moved, of which the card has the new name alone', 'old.md', 'new.md', 'similarity index 90%', 'rename from old.md', 'rename to new.md', 'index 1..2 100644'),
  headed('a file that is copied, of which the card has the new name alone', 'a.md', 'b.md', 'similarity index 90%', 'copy from a.md', 'copy to b.md', 'index 1..2 100644'),
  headed('a file that is moved and has its mode changed', 'old.sh', 'new.sh', ...MODES, 'similarity index 90%', 'rename from old.sh', 'rename to new.sh', 'index 1..2'),
  made('a new file of the ordinary mode', 'run.sh', '100644'),
  made('a new file that runs', 'run.sh', '100755'),
  made('a new file that is a link to another', 'latest', '120000'),
];

const nothingToDraw = [
  alone('a patch that says no more than that a binary file differs', BINARY),
  alone('a patch that changes no more than the mode of a file', MAY_RUN, 'run.sh'),
  alone('a patch that only moves a file', MOVED, 'new.md'),
  alone('where no file can be read, all of the patch is unread', `diff --git a/web/logo.png b/web/logo.png\nindex 1..2 100644\n${BINARY}`),
  alone('the same of a file in letters', HEADING + ENCODED),
  alone('an empty patch has nothing to read', ''),
];

const lines = [
  change(
    'a line of a file that says such a thing is a line of it',
    '@@ -1,3 +1,4 @@\n+Binary files a/x and b/x differ\n GIT binary patch\n literal 5\n new mode 100755\n',
    1,
  ),
];

export const asked: readonly Question[] = [...amongText, ...encoded, ...withoutLines, ...besideLines, ...nothingToDraw, ...lines];

export function askedOf({ diff, others }: Question): object {
  const { files, unread } = askedChange(diff, others);
  return { files: files.map(fileOf), unread: unread || undefined };
}
