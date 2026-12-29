/** The files a step or a request changes, read out of the one patch it comes with. */
import { describe, expect, it } from 'vitest';
import { changedFiles, type ChangedFile } from '../src/features/chat/blocks/changedFiles';
import type { DiffInfo } from '../src/protocol/types';
import { threeFiles } from './threeFiles';

const CUT = '\n…[truncated]';

const drawn = ({ lines }: ChangedFile): string[] => lines.map(({ kind, text }) => `${kind}:${text}`);
const fates = (files: ChangedFile[]) => files.map(({ fate, movedTo }) => (movedTo ? `to ${movedTo}` : fate));
const inBrief = (files: ChangedFile[]) => files.map(({ path, folder, count }) => [path, folder, count?.additions, count?.deletions]);

describe('the files of a patch', () => {
  it('have their own names, places, counts and lines', () => {
    const files = changedFiles(threeFiles, 2);
    expect(inBrief(files)).toEqual([
      ['package.json', '', 1, 1],
      ['src/lib/clock.ts', 'src/lib', 2, 0],
      ['db/seed.sql', 'db', 0, 2],
    ]);
    expect(files.map(drawn)).toEqual([
      ['same:  "devDependencies": {', 'del:    "vite": "^5.4.0"', 'add:    "vite": "^6.0.0"', 'same:  }'],
      ['add:export const now = () => performance.now();', 'add:export const later = (ms: number) => now() + ms;'],
      // A comment of SQL that was removed looks like the first name of another file.
      ['del:-- what every test begins with', 'del:insert into users values (1);'],
    ]);
  });

  it('are where they are, in the project or out of it', () => {
    const patch = ['b/index.ts', 'b/a/index.ts', 'b//etc/hosts', 'b//Users/me/notes/to do.md']
      .map((name) => `--- /dev/null\n+++ ${name}\n@@ -0,0 +1,1 @@\n+x\n`)
      .join('');
    const files = changedFiles({ path: '/dev/index.ts', additions: 4, deletions: 0, patch }, 3);
    expect(files.map(({ folder }) => folder)).toEqual(['', 'a', '/etc', '~/notes']);
  });

  it('may have no lines, and are there all the same', () => {
    const patch = '--- /dev/null\n+++ b/pkg/__init__.py\n@@ -0,0 +0,0 @@\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a\n+b\n';
    const files = changedFiles({ path: '/dev/pkg/__init__.py', additions: 1, deletions: 1, patch }, 1);
    expect(inBrief(files)).toEqual([
      ['pkg/__init__.py', 'pkg', 0, 0],
      ['a.py', '', 1, 1],
    ]);
    expect(files.map(drawn)).toEqual([[], ['del:a', 'add:b']]);
  });
});

describe('a change to one file', () => {
  const diff: DiffInfo = { path: '/dev/web/a.py', additions: 9, deletions: 4, patch: '@@ -1 +1 @@\n-a\n+b\n' };

  it('is told as the device tells it, whether the patch names the file or not', () => {
    for (const patch of [diff.patch, `--- a/a.py\n+++ b/a.py\n${diff.patch}`]) {
      expect(inBrief(changedFiles({ ...diff, patch }, 0))).toEqual([['/dev/web/a.py', '', 9, 4]]);
    }
  });

  it('is counted by the device where the patch was cut, too', () => {
    const [file] = changedFiles({ ...diff, patch: `${diff.patch}${CUT}`, patch_truncated: true }, 0);
    expect(file?.count).toMatchObject({ additions: 9, deletions: 4 });
  });

  it('keeps every line that a cut left, a comment of dashes at its end as well', () => {
    const [file] = changedFiles({ ...diff, patch: `@@ -1,2 +0,0 @@\n-a\n--- b${CUT}`, patch_truncated: true }, 0);
    expect(file && drawn(file)).toEqual(['del:a', 'del:-- b', 'same:…[truncated]']);
  });

  it('is none without a patch, which a brief page leaves out', () => {
    expect(changedFiles({ path: 'a.py', additions: 1, deletions: 1, patch_truncated: true }, 0)).toEqual([]);
  });
});

describe('what becomes of a file itself', () => {
  const EDIT = '@@ -1 +1 @@\n-a\n+b\n';
  const MOVE = '\n\nMoved to: /Users/me/dev/web/src/lib/time.ts';
  const moving = (lines: string): string => `--- a/src/clock.ts\n+++ b/src/clock.ts\n${lines}${MOVE}\n`;
  const one = (patch: string): ChangedFile[] => changedFiles({ path: '/Users/me/dev/web/src/clock.ts', additions: 1, deletions: 1, patch }, 0);

  it('is said by the side it does not exist on', () => {
    expect(fates(changedFiles(threeFiles, 2))).toEqual([undefined, 'new', 'deleted']);
    expect(fates(one('--- /dev/null\n+++ b/src/clock.ts\n@@ -0,0 +0,0 @@\n'))).toEqual(['new']);
    expect(fates(one('--- a/src/clock.ts\n+++ /dev/null\n@@ -0,0 +0,0 @@\n'))).toEqual(['deleted']);
  });

  it('is not guessed from the lines', () => {
    // A file that is written whole may have been there, and one that loses every line stays.
    expect(fates(one('--- a/src/clock.ts\n+++ b/src/clock.ts\n@@ -0,0 +1 @@\n+a\n'))).toEqual([undefined]);
    expect(fates(one('@@ -1 +0,0 @@\n-a\n'))).toEqual([undefined]);
  });

  it('is where it goes, which is no line of the file', () => {
    const files = changedFiles({ ...threeFiles, patch: threeFiles.patch + moving(EDIT) + moving('@@ -0,0 +0,0 @@\n') }, 4);
    expect(fates(files).slice(3)).toEqual(['to src/lib/time.ts', 'to src/lib/time.ts']);
    expect(files.slice(3).map(drawn)).toEqual([['del:a', 'add:b'], []]);
  });

  it('is a place in full where nothing says which folder the session is in', () => {
    const [file] = one(`${EDIT}${MOVE}`);
    expect(file).toMatchObject({ movedTo: '~/dev/web/src/lib/time.ts', count: { additions: 1, deletions: 1 } });
    expect(file && drawn(file)).toEqual(['del:a', 'add:b']);
  });

  it('is not taken from a page that says such a thing', () => {
    const [file] = one('@@ -1,4 +1,4 @@\n-a\n+b\n \n \n Moved to: /docs/new.md\n');
    expect(file?.movedTo).toBeUndefined();
    expect(file && drawn(file).at(-1)).toBe('same:Moved to: /docs/new.md');
  });

  it('is not said of a file the patch was cut in, since half a path is another place', () => {
    const patch = threeFiles.patch + moving(EDIT);
    for (const mark of [CUT, '']) {
      for (let end = patch.indexOf('Moved to: /') + 'Moved to: /'.length; end <= patch.length; end += 1) {
        const cut = changedFiles({ ...threeFiles, patch: patch.slice(0, end) + mark, patch_truncated: true }, 3);
        expect(fates(cut).at(-1), `cut at ${end}`).toBeUndefined();
        expect(drawn(cut.at(-1)!).join(), `cut at ${end}`).toContain('Moved to: /');
      }
    }
  });
});

describe('several files from a device that does not name them', () => {
  it('stay together, with how many they are', () => {
    const patch = '@@ -1 +1 @@\n-a\n+b\n@@ -1 +1 @@\n-c\n+d\n';
    const files = changedFiles({ path: 'src/a.py', additions: 2, deletions: 2, patch }, 1);
    expect(files).toMatchObject([{ path: 'src/a.py', folder: '', others: 1, count: { additions: 2, deletions: 2 } }]);
    // Whose place it is that such a patch ends with, it does not say either.
    const [moved] = changedFiles({ path: 'src/a.py', additions: 2, deletions: 2, patch: `${patch}\n\nMoved to: /dev/c.py` }, 1);
    expect(moved?.movedTo).toBeUndefined();
    expect(moved && drawn(moved).at(-1)).toBe('moved:Moved to: /dev/c.py');
  });
});

describe('a patch of several files that was cut', () => {
  const whole = changedFiles(threeFiles, 2);
  const cutAt = (end: number, mark: string): ChangedFile[] =>
    changedFiles({ ...threeFiles, patch: threeFiles.patch.slice(0, end) + mark, patch_truncated: true }, 2);

  it('says nothing of how much the last of them changes', () => {
    const end = threeFiles.patch.indexOf('+export const later');
    expect(inBrief(cutAt(end, CUT))).toEqual([
      ['package.json', '', 1, 1],
      ['src/lib/clock.ts', 'src/lib', undefined, undefined],
    ]);
    // The device's own count is of all three, so it is not the first one's.
    expect(inBrief(cutAt(threeFiles.patch.indexOf('+    "vite"'), CUT))).toEqual([['package.json', '', undefined, undefined]]);
  });

  it('gives no file a line that is not its own, wherever the cut is', () => {
    const begins = threeFiles.patch.indexOf('-    "vite"');
    for (const mark of [CUT, '']) {
      for (let end = begins; end <= threeFiles.patch.length; end += 1) {
        const files = cutAt(end, mark);
        files.forEach((file, index) => {
          const own = whole[index]!;
          const at = `cut at ${end}, ${file.path}`;
          expect(file.path, at).toBe(own.path);
          const changed = file.lines.filter(({ kind }) => kind === 'add' || kind === 'del');
          const all = own.lines.filter(({ kind }) => kind === 'add' || kind === 'del');
          if (index < files.length - 1) expect(changed, at).toEqual(all);
          changed.forEach(({ kind, text }, line) => {
            expect(all[line]?.kind, at).toBe(kind);
            expect(all[line]?.text.startsWith(text), at).toBe(true);
          });
        });
      }
    }
  });
});
