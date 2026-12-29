/** A title that names the first of several files and counts the others (PROTOCOL.md 5.5). */
import { afterEach, describe, expect, it } from 'vitest';
import { andMore, filesNamed } from '../src/lib/filesNamed';
import { useSettings } from '../src/stores/settings';

afterEach(() => useSettings.setState({ language: 'en' }));

describe('a title that counts files', () => {
  it('is the first of them and how many more there are', () => {
    expect(filesNamed('read', { title: 'src/a.py +2 more' })).toEqual({ first: 'src/a.py', more: 2 });
    expect(filesNamed('edit', { title: 'My notes.md +12 more' })).toEqual({ first: 'My notes.md', more: 12 });
    expect(filesNamed('write', { title: 'a.py +1 more' })).toEqual({ first: 'a.py', more: 1 });
  });

  it('is one only where it ends in the count, and only of files', () => {
    for (const title of ['a.py', '', '+2 more', 'a.py+2 more', 'a.py +0 more', '4 files in tests/ and auth/']) {
      expect(filesNamed('read', { title })).toEqual({ first: title, more: 0 });
    }
    for (const kind of ['shell', 'search', 'web', 'tool', 'subagent'] as const) {
      expect(filesNamed(kind, { title: 'plus +2 more' })).toEqual({ first: 'plus +2 more', more: 0 });
    }
  });

  it('is said in the language of the interface', () => {
    expect(andMore('a.py', 0)).toBe('a.py');
    expect(andMore('a.py', 2)).toBe('a.py and 2 more');
    useSettings.setState({ language: 'zh-Hans' });
    expect(andMore('a.py', 0)).toBe('a.py');
    expect(andMore('a.py', 2)).toBe('a.py 等 3 个文件');
  });
});

describe('a file with "+2 more" in its own name', () => {
  const TITLE = 'docs/notes +2 more';

  it('is one file where the name goes on after it', () => {
    expect(filesNamed('read', { title: `${TITLE}.md` })).toEqual({ first: `${TITLE}.md`, more: 0 });
  });

  it('keeps it before a count of others', () => {
    const counted = { title: `${TITLE} +1 more`, diff: { path: TITLE } };
    expect(filesNamed('edit', counted)).toEqual({ first: TITLE, more: 1 });
    expect(filesNamed('edit', { title: counted.title })).toEqual({ first: TITLE, more: 1 });
  });

  it.each([
    ['the path the agent gave', { input: { file_path: `/dev/orbit/${TITLE}` } }],
    ['the path of the change', { diff: { path: TITLE } }],
    ['the command that read it', { input: { command: `/bin/zsh -lc "cat '${TITLE}'"` } }],
    ['a command that escapes it', { input: { command: 'cat docs/notes\\ +2\\ more' } }],
    ['the words of a command', { input: { command: ['cat', TITLE] } }],
  ])('is one file by %s', (_, given) => {
    expect(filesNamed('read', { title: TITLE, ...given })).toEqual({ first: TITLE, more: 0 });
  });

  it('is one file on Windows too', () => {
    const title = 'docs\\notes +2 more';
    const input = { file_path: `C:\\dev\\orbit\\${title}` };
    expect(filesNamed('read', { title, input })).toEqual({ first: title, more: 0 });
  });

  it('is the first of three where what was read is another name', () => {
    const input = { command: 'cat docs/notes docs/b.md docs/c.md' };
    expect(filesNamed('read', { title: TITLE, input })).toEqual({ first: 'docs/notes', more: 2 });
  });
});
