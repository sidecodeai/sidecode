/** What is drawn of a change: a card for each file of it. */
import { afterEach, describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DiffView } from '../src/features/chat/blocks/DiffView';
import type { DiffInfo } from '../src/protocol/types';
import { useSettings } from '../src/stores/settings';
import { threeFiles } from './threeFiles';

const draw = (diff: DiffInfo, others = 0) => render(<DiffView diff={diff} others={others} />);

/** The heading of every card, in four parts: the file, where it is, what becomes of it, how much of it changes. */
const PARTS = ['.file-name', '.code-card-folder', '.code-card-fate', '.code-card-aside'];
const heads = () =>
  [...document.querySelectorAll('.code-card-head')].map((head) =>
    PARTS.map((part) => head.querySelector(part)?.textContent ?? '').join(' | '),
  );
const MOVE = '--- a/src/clock.ts\n+++ b/src/clock.ts\n@@ -0,0 +0,0 @@\n\n\nMoved to: /Users/me/dev/web/src/lib/clock.ts\n';
const linesOf = (card: Element) => [...card.querySelectorAll('.diff-line')].map((line) => line.textContent?.replace('\n', ''));

afterEach(() => {
  useSettings.setState({ language: 'en' });
});

describe('a change to several files', () => {
  it('has a card for each, and no names among the lines', () => {
    draw(threeFiles, 2);
    expect(heads()).toEqual([
      'package.json |  |  | +1 −1',
      'clock.ts | src/lib | New | +2 −0',
      'seed.sql | db | Deleted | +0 −2',
    ]);
    expect([...document.querySelectorAll('.code-card')].map(linesOf)).toEqual([
      ['   "devDependencies": {', '-    "vite": "^5.4.0"', '+    "vite": "^6.0.0"', '   }'],
      ['+export const now = () => performance.now();', '+export const later = (ms: number) => now() + ms;'],
      ['--- what every test begins with', '-insert into users values (1);'],
    ]);
  });

  it('says where a file goes that is moved', () => {
    const { rerender } = draw({ ...threeFiles, patch: threeFiles.patch + MOVE }, 3);
    expect(heads().at(-1)).toBe('clock.ts | src | Moved to src/lib/clock.ts | +0 −0');
    expect(screen.queryByText(/Moved to: /)).toBeNull();
    useSettings.setState({ language: 'zh-Hans' });
    rerender(<DiffView diff={{ ...threeFiles, patch: threeFiles.patch + MOVE }} others={3} />);
    expect(heads().slice(1)).toEqual([
      'clock.ts | src/lib | 新建 | +2 −0',
      'seed.sql | db | 删除 | +0 −2',
      'clock.ts | src | 移动到 src/lib/clock.ts | +0 −0',
    ]);
  });

  it('is read out card by card, by the file, what becomes of it and how much of it changes', () => {
    draw(threeFiles, 2);
    const [edited, made, gone, ...more] = screen.getAllByRole('group');
    expect(edited).toHaveAccessibleName(/^package\.json\s*\+1 −1$/);
    expect(made).toHaveAccessibleName(/^clock\.ts\s*src\/lib\s*New\s*\+2 −0$/);
    expect(gone).toHaveAccessibleName(/^seed\.sql\s*db\s*Deleted\s*\+0 −2$/);
    expect(more).toEqual([]);
  });

  it('has only the heading of one with no lines', () => {
    const patch = `${threeFiles.patch}--- /dev/null\n+++ b/src/empty.ts\n@@ -0,0 +0,0 @@\n`;
    draw({ ...threeFiles, patch }, 3);
    expect(heads().at(-1)).toBe('empty.ts | src | New | +0 −0');
    expect([...document.querySelectorAll('.code-card')].at(-1)?.querySelector('pre')).toBeNull();
  });

  it('is held at the first files when there are many, and says how many more there are', async () => {
    const file = (n: number) => `--- /dev/null\n+++ b/f${n}.ts\n@@ -0,0 +1,1 @@\n+x\n`;
    const of = (count: number): DiffInfo => ({
      path: 'f1.ts',
      additions: count,
      deletions: 0,
      patch: Array.from({ length: count }, (_, i) => file(i + 1)).join(''),
    });
    const { rerender } = draw(of(6), 5);
    expect(heads()).toHaveLength(6);
    expect(screen.queryByRole('button')).toBeNull();

    rerender(<DiffView diff={of(8)} others={7} />);
    expect(heads()).toHaveLength(5);
    await userEvent.click(screen.getByRole('button', { name: '3 more files' }));
    expect(heads()).toHaveLength(8);
    await userEvent.click(screen.getByRole('button', { name: 'Show less' }));
    expect(heads()).toHaveLength(5);
  });

  it('draws what a name hides', () => {
    const patch = threeFiles.patch.replace('src/lib/clock.ts', 'src/l\u200bib/gnp\u202e.sh') + MOVE.replace('lib/clock', 'cl\u200bock');
    draw({ ...threeFiles, patch }, 3);
    expect(heads()[1]).toBe('gnpU+202E.sh | src/lU+200Bib | New | +2 −0');
    expect(heads()[3]).toBe('clock.ts | src | Moved to src/clU+200Bock.ts | +0 −0');
  });

  it('says how many files a card is of where the device does not tell them apart', () => {
    const path = '/Users/me/dev/web/src/a.py';
    draw({ path, additions: 2, deletions: 2, patch: '@@ -1 +1 @@\n-a\n+b\n@@ -1 +1 @@\n-c\n+d\n' }, 2);
    expect(document.querySelectorAll('.code-card')).toHaveLength(1);
    // The path is whole here, as the only one there is.
    expect(document.querySelector('.code-card-head')).toHaveTextContent(/~\/dev\/web\/src\/a\.py and 2 more\+2 −2$/);
    const names = [...document.querySelectorAll('.file-name > .path-part')].map((name) => name.textContent);
    expect(names).toEqual(['~/', 'dev/', 'web/', 'src/', 'a.py']);
  });
});

describe('a change to one file', () => {
  it('is one card with the name of the file and what the device counted', () => {
    draw({ path: '/dev/web/src/a.py', additions: 9, deletions: 4, patch: '--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n-a\n+b\n' });
    expect(heads()).toEqual(['a.py |  |  | +9 −4']);
    expect(linesOf(document.body)).toEqual(['-a', '+b']);
  });

  it('says so when the file is new, goes or is moved, an empty one as well', () => {
    const change = (patch: string): DiffInfo => ({ path: '/Users/me/dev/web/src/clock.ts', additions: 0, deletions: 0, patch });
    const { rerender } = draw(change('--- /dev/null\n+++ b/src/clock.ts\n@@ -0,0 +0,0 @@\n'));
    expect(heads()).toEqual(['clock.ts |  | New | +0 −0']);
    expect(screen.getByRole('group')).toHaveAccessibleName(/^clock\.ts\s*New\s*\+0 −0$/);
    expect(document.querySelector('pre')).toBeNull();
    rerender(<DiffView diff={change('--- a/src/clock.ts\n+++ /dev/null\n@@ -0,0 +0,0 @@\n')} others={0} />);
    expect(heads()).toEqual(['clock.ts |  | Deleted | +0 −0']);
    rerender(<DiffView diff={change('\n\nMoved to: /Users/me/dev/web/src/lib/clock.ts')} others={0} />);
    expect(heads()).toEqual(['clock.ts |  | Moved to ~/dev/web/src/lib/clock.ts | +0 −0']);
    expect(document.querySelector('pre')).toBeNull();
  });
});
