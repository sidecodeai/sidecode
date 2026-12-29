import { describe, expect, it } from 'vitest';
import { editPatch, patchSays } from '../src/features/chat/cards/editPatch';

describe('the patch of an edit that has not been made', () => {
  it('draws the changed lines, with the ones both sides share around them', () => {
    const diff = editPatch(
      'auth/tokens.py',
      { old_string: 'def f():\n    a = 1\n    return a', new_string: 'def f():\n    a = 2\n    b = 3\n    return a' },
      false,
    );
    expect(diff).toEqual({
      path: 'auth/tokens.py',
      additions: 2,
      deletions: 1,
      patch: [
        '--- a/auth/tokens.py',
        '+++ b/auth/tokens.py',
        '@@ -1,3 +1,4 @@',
        ' def f():',
        '-    a = 1',
        '+    a = 2',
        '+    b = 3',
        '     return a',
        '',
      ].join('\n'),
    });
  });

  it('draws a new file whole, and an emptied one', () => {
    expect(editPatch('a.txt', { content: 'one\ntwo\n' }, false)).toMatchObject({
      additions: 2,
      deletions: 0,
      patch: '--- a/a.txt\n+++ b/a.txt\n@@ -0,0 +1,2 @@\n+one\n+two\n',
    });
    expect(editPatch('a.txt', { old_string: 'one', new_string: '' }, false)).toMatchObject({
      additions: 0,
      deletions: 1,
    });
  });

  it('draws several edits as so many hunks, whichever way the agent names them', () => {
    const claude = editPatch('a', { edits: [{ old_string: 'x', new_string: 'y' }, { old_string: 'p', new_string: 'q' }] }, false);
    const pi = editPatch('a', { edits: [{ oldText: 'x', newText: 'y' }, { oldText: 'p', newText: 'q' }] }, false);
    expect(claude).toEqual(pi);
    expect(claude?.patch?.match(/^@@/gm)).toHaveLength(2);
    expect(claude).toMatchObject({ additions: 2, deletions: 2 });
  });

  it('says that the device cut what it was given', () => {
    expect(editPatch('a', { content: 'x' }, true)?.patch_truncated).toBe(true);
    expect(editPatch('a', { content: 'x' }, false)).not.toHaveProperty('patch_truncated');
  });

  it('draws a new file whatever its agent calls the text', () => {
    const text = '@@ -0,0 +1,1 @@\n+one\n';
    expect(editPatch('a.txt', { Path: 'a.txt', Content: 'one\n' }, false)?.patch).toContain(text);
    expect(editPatch('a.txt', { path: 'a.txt', content: 'one\n' }, false)?.patch).toContain(text);
  });

  it('is of one way to name a change alone, and says so of the rest', () => {
    const input = { old_string: 'x', new_string: 'y', content: 'not in the patch' };
    expect(editPatch('a', input, false)?.patch).not.toContain('not in the patch');
    expect(Object.keys(input).map((field) => patchSays(field, input))).toEqual([true, true, false]);
  });

  it('draws nothing it would have to guess at', () => {
    expect(editPatch('a', {}, false)).toBeNull();
    expect(editPatch('a', { file_path: 'a' }, false)).toBeNull();
    expect(editPatch('a', { old_string: 'x' }, false)).toBeNull();
    expect(editPatch('a', { edits: [] }, false)).toBeNull();
    expect(editPatch('a', { edits: [{ old_string: 'x', new_string: 'y' }, 'cut'] }, false)).toBeNull();
  });
});
