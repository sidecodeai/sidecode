/** What the details of a step are read from: a tool call's input and a patch's lines. */
import { describe, expect, it } from 'vitest';
import { drawnLines, patchLines } from '../src/features/chat/blocks/patchLines';
import { stepInput } from '../src/features/chat/blocks/stepInput';
import { toolKindOf } from '../src/features/chat/stepWords';
import type { ToolCallEvent } from '../src/protocol/types';
import { itemOf, numbered, tool } from './timelineItems';

const inputOf = (event: Record<string, unknown>) => {
  const call = itemOf(numbered(event)[0]!).event as ToolCallEvent;
  return stepInput(call, toolKindOf(call));
};

describe('the input of a tool call', () => {
  it('gives a command whole, with what it is for and where it ran', () => {
    const input = { command: 'cd web && npm test\n  --run', description: 'Run the tests', timeout: 5000, cwd: '/dev/web' };
    expect(inputOf(tool('s', 'shell', 'cd web && npm test', { input }))).toEqual({
      command: 'cd web && npm test\n  --run',
      notes: ['Run the tests', '/dev/web'],
      prompt: undefined,
      todos: undefined,
      rest: { timeout: 5000 },
    });
  });

  it('takes the command from the title when the input has none', () => {
    expect(inputOf(tool('s', 'shell', 'git status')).command).toBe('git status');
    // The title may be no more than the tool's own name.
    expect(inputOf({ ...tool('s', 'shell', 'KillShell'), tool: 'KillShell' }).command).toBeUndefined();
  });

  it('knows the command by whatever name an agent has for it, and without the shell around it', () => {
    const command = (input: Record<string, unknown>) => inputOf(tool('s', 'shell', 'npm', { input }));
    expect(command({ CommandLine: 'npm test', Cwd: '/dev/web' })).toMatchObject({ command: 'npm test', notes: ['/dev/web'], rest: undefined });
    expect(command({ command: "/bin/zsh -lc 'npm test'" })).toMatchObject({ command: 'npm test', rest: undefined });
    // As the device has it of a session it only watches.
    expect(command({ command: '/bin/zsh -lc npm run typecheck' })).toMatchObject({ command: 'npm run typecheck', rest: undefined });
  });

  it('gives the command of a reading that was one, beside the file its title names', () => {
    // Codex reads with a command, for it has no tool to read with (PROTOCOL 5.5).
    const input = { command: "/bin/zsh -lc 'sed -n 1,80p a.py && cat b.py'", cwd: '/dev/web' };
    expect(inputOf(tool('r', 'read', 'a.py +1 more', { input }))).toEqual({
      command: 'sed -n 1,80p a.py && cat b.py',
      notes: ['/dev/web'],
      prompt: undefined,
      todos: undefined,
      rest: undefined,
    });
    // The title of a reading is a file, never what was run.
    expect(inputOf(tool('r', 'read', 'a.py', { input: { file_path: '/dev/web/a.py' } })).command).toBeUndefined();
  });

  it('gives a sub-agent’s brief, and what kind of agent it is', () => {
    const input = { description: 'Audit clocks', prompt: 'Look at every clock.', subagent_type: 'Explore' };
    expect(inputOf(tool('t', 'subagent', 'Audit clocks', { input }))).toMatchObject({
      prompt: 'Look at every clock.',
      notes: ['Explore'],
      rest: undefined,
    });
  });

  it('gives a to-do list as lines, and as it was sent when it is not one', () => {
    const todos = [
      { content: 'Find it', status: 'completed' },
      { content: 'Fix it', status: 'in_progress' },
    ];
    expect(inputOf(tool('l', 'todo', '2 items', { input: { todos } })).todos).toEqual([
      { text: 'Find it', done: true },
      { text: 'Fix it', done: false },
    ]);
    const odd = inputOf(tool('l', 'todo', '2 items', { input: { todos: ['just words'] } }));
    expect(odd.todos).toBeUndefined();
    expect(odd.rest).toEqual({ todos: ['just words'] });
  });

  it('does not say again what the title or the patch says', () => {
    expect(inputOf(tool('r', 'read', 'auth/session.py', { input: { file_path: '/dev/gateway/auth/session.py', offset: 40 } })).rest).toEqual({
      offset: 40,
    });
    expect(inputOf(tool('q', 'search', 'clock in tests', { input: { pattern: 'clock', path: 'tests' } })).rest).toEqual({ path: 'tests' });
    const diff = { path: 'a.py', additions: 1, deletions: 1, patch: '@@ -1 +1 @@\n-a\n+b' };
    const input = { file_path: '/dev/a.py', old_string: 'a', new_string: 'b' };
    expect(inputOf(tool('e', 'edit', 'a.py', { input, diff })).rest).toBeUndefined();
    // Without the patch, which a brief page leaves out, they are all there is.
    expect(inputOf(tool('e', 'edit', 'a.py', { input })).rest).toEqual({ old_string: 'a', new_string: 'b' });
  });
});

describe('the lines of a patch', () => {
  const kinds = (patch: string): string[] => patchLines(patch).map(({ kind, text }) => `${kind}:${text}`);

  it('are told apart, and lose the sign they begin with', () => {
    expect(kinds('--- a/x.py\n+++ b/x.py\n@@ -1,3 +1,3 @@ def f():\n import os\n-a = 1\n+a = 2\n')).toEqual([
      'file:x.py',
      'gap:def f():',
      'same:import os',
      'del:a = 1',
      'add:a = 2',
    ]);
  });

  it('are not a heading for having dashes in them', () => {
    // A comment of SQL that was removed and one that was added.
    expect(kinds('@@ -1,2 +1,2 @@\n--- the old way\n+++ the new way\n select 1')).toEqual([
      'gap:',
      'del:-- the old way',
      'add:++ the new way',
      'same:select 1',
    ]);
  });

  it('go on through several files, with what git says about each left out', () => {
    const patch = [
      'diff --git a/a.py b/a.py',
      'index 1..2 100644',
      '--- a/a.py',
      '+++ b/a.py',
      '@@ -1 +1 @@',
      '-a',
      '+b',
      '\\ No newline at end of file',
      'diff --git a/b.py b/b.py',
      'new file mode 100644',
      '--- /dev/null',
      '+++ b/b.py',
      '@@ -0,0 +1 @@',
      '+c',
    ].join('\n');
    expect(kinds(patch)).toEqual(['file:a.py', 'gap:', 'del:a', 'add:b', 'file:b.py', 'gap:', 'add:c']);
    // The card's own heading names the first of them.
    expect(drawnLines(patch).map(({ kind }) => kind)).toEqual(['del', 'add', 'file', 'add']);
  });

  it('go on past a file that has none, whichever of several it is', () => {
    // As the device has them from Codex: each file under its names, an empty one with a hunk of nothing.
    const empty = '--- /dev/null\n+++ b/pkg/__init__.py\n@@ -0,0 +0,0 @@\n';
    const change = '--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a\n+b\n';
    const drawn = (patch: string): string[] => drawnLines(patch).map(({ kind, text }) => `${kind}:${text}`);
    expect(drawn(empty + change)).toEqual(['file:a.py', 'del:a', 'add:b']);
    expect(drawn(change + empty)).toEqual(['del:a', 'add:b', 'file:pkg/__init__.py']);
  });

  it('are told apart in a patch that is still being written, too', () => {
    // Codex has no line numbers yet for the files it changes, and has them for one it adds whole.
    const patch = '--- a/a.py\n+++ b/a.py\n@@ class Clock:\n-a\n+b\n@@\n+c\n--- /dev/null\n+++ b/b.py\n@@ -0,0 +1,1 @@\n+d\n';
    expect(kinds(patch)).toEqual([
      'file:a.py',
      'gap:class Clock:',
      'del:a',
      'add:b',
      'gap:',
      'add:c',
      'file:b.py',
      'gap:',
      'add:d',
    ]);
  });

  it('end with where the file goes when it is moved, which has no sign', () => {
    const change = '@@ -1,3 +1,3 @@\n-a\n+b\n';
    expect(kinds(`${change}\n\nMoved to: /dev/b.py`)).toEqual(['gap:', 'del:a', 'add:b', 'moved:Moved to: /dev/b.py']);
    // A page may say such a thing, too: that is a line of it like any other.
    expect(kinds(`${change} \n \n Moved to: /dev/b.py`)).toEqual(['gap:', 'del:a', 'add:b', 'same:', 'same:', 'same:Moved to: /dev/b.py']);
  });

  it('are drawn from the first of them, with what it is in where the patch says', () => {
    expect(drawnLines('@@ -8,2 +8,2 @@ class Clock:\n a\n@@ -40 +40 @@\n+b').map(({ kind, text }) => `${kind}:${text}`)).toEqual([
      'gap:class Clock:',
      'same:a',
      'gap:',
      'add:b',
    ]);
  });

  it('are what there is of a patch that has only headings, or none', () => {
    expect(kinds('--- a/x.py\n+++ b/x.py\n-a\n+b')).toEqual(['file:x.py', 'del:a', 'add:b']);
    expect(kinds('+one\n+two')).toEqual(['add:one', 'add:two']);
    expect(drawnLines('--- a/x.py\n+++ b/x.py')).toEqual([]);
  });
});
