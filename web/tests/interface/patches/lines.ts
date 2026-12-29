/** The lines of a patch, told apart by what they are. */
import { countOf, drawnLines, patchLines, type PatchLine } from '../../../src/features/chat/blocks/patchLines';

interface Question {
  readonly name: string;
  readonly patch: string;
}

/** What a device sends of a file Codex adds empty: its names, and a hunk of nothing. */
const EMPTY = '--- /dev/null\n+++ b/pkg/__init__.py\n@@ -0,0 +0,0 @@\n';
const CHANGE = '--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a\n+b\n';

/** What git says of a file besides its lines. */
const FROM_GIT = [
  'diff --git a/a.py b/a.py',
  'index 1..2 100644',
  '--- a/a.py',
  '+++ b/a.py',
  '@@ -1 +1 @@',
  '-a',
  '+b',
  '\\ No newline at end of file',
  'diff --git a/run.sh b/bin/run.sh',
  'old mode 100644',
  'new mode 100755',
  'similarity index 100%',
  'rename from run.sh',
  'rename to bin/run.sh',
  'diff --git a/logo.png b/logo.png',
  'Binary files a/logo.png and b/logo.png differ',
  'diff --git a/b.py b/b.py',
  'new file mode 100644',
  '--- /dev/null',
  '+++ b/b.py',
  '@@ -0,0 +1 @@',
  '+c',
].join('\n');

export const lines: readonly Question[] = [
  {
    name: 'a file, and what its lines are in',
    patch: '--- a/x.py\n+++ b/x.py\n@@ -1,3 +1,3 @@ def f():\n import os\n-a = 1\n+a = 2\n',
  },
  { name: 'a patch that does not name its file', patch: '@@ -1 +1 @@\n-a\n+b\n' },
  {
    name: 'two places of a file, and what is left out between them',
    patch: '@@ -8,2 +8,2 @@ class Clock:\n a\n@@ -40 +40 @@\n+b',
  },
  {
    name: 'comments of dashes and of pluses are lines, and not the names of a file',
    patch: '@@ -1,2 +1,2 @@\n--- the old way\n+++ the new way\n select 1',
  },
  { name: 'several files, and what git says of each besides', patch: FROM_GIT },
  { name: 'a file that is new, and one that goes', patch: `${EMPTY}--- a/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-b\n` },
  { name: 'an empty file before another', patch: EMPTY + CHANGE },
  { name: 'an empty file after another', patch: CHANGE + EMPTY },
  { name: 'a time behind the names of a file', patch: '--- a/x.py\t2026-12-23 14:00\n+++ b/x.py\t2026-12-23 14:05\n@@ -1 +1 @@\n-a\n+b\n' },
  {
    name: 'a patch that is still being written, without the numbers of its lines',
    patch: '--- a/a.py\n+++ b/a.py\n@@ class Clock:\n-a\n+b\n@@\n+c\n--- /dev/null\n+++ b/b.py\n@@ -0,0 +1,1 @@\n+d\n',
  },
  { name: 'names, and lines that nothing says the place of', patch: '--- a/x.py\n+++ b/x.py\n-a\n+b' },
  { name: 'names, and no line', patch: '--- a/x.py\n+++ b/x.py' },
  { name: 'nothing but lines', patch: '+one\n+two' },
  { name: 'where a file goes is told apart from its lines', patch: '@@ -1 +1 @@\n-a\n+b\n\n\nMoved to: /dev/b.py' },
  { name: 'a page may say such a thing, which is a line of it', patch: '@@ -1,3 +1,4 @@\n+a\n \n \n Moved to: /dev/b.py' },
  { name: 'an empty line that has lost its blank', patch: '@@ -1,3 +1,3 @@\n a\n\n-b\n+c\n' },
  { name: 'the line that says a patch was cut is one of its lines', patch: '@@ -1,2 +1,2 @@\n-a\n+b\n…[truncated]' },
];

/** What is drawn of a patch says only then something else when there is more to it than the lines of one file. */
export function linesOf({ patch }: Question): object {
  const all = patchLines(patch);
  const drawn = drawnLines(patch);
  return { lines: all, drawn: isSame(all, drawn) ? undefined : drawn, count: countOf(all) };
}

const isSame = (one: readonly PatchLine[], other: readonly PatchLine[]): boolean =>
  JSON.stringify(one) === JSON.stringify(other);
