/**
 * An agent's words as they are drawn: files that copy their path, links that
 * still lead somewhere, and code, changes and tables in cards of their own.
 * `docs/DESIGN.md` § "The timeline".
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Markdown from '../src/features/chat/Markdown';
import { copyText } from '../src/lib/clipboard';
import { strings } from '../src/strings';

vi.mock('../src/lib/clipboard', () => ({ copyText: vi.fn(() => Promise.resolve()) }));

beforeEach(() => vi.mocked(copyText).mockClear());
afterEach(cleanup);

const draw = (text: string): HTMLElement => render(<Markdown text={text} />).container;

const fileButton = (path: string): HTMLElement =>
  screen.getByRole('button', { name: `${strings.bar.copyPath} ${path}` });

/** Every file chip in the text, by the name on it. */
const chips = (container: HTMLElement): (string | null)[] =>
  [...container.querySelectorAll('.path .file-name')].map((name) => name.textContent);

describe('a file in a sentence', () => {
  it('goes by its name, and copies the path as the agent wrote it', async () => {
    const container = draw('The cause is in `auth/session.py:42`.');
    expect(chips(container)).toEqual(['session.py:42']);

    await userEvent.click(fileButton('auth/session.py:42'));

    expect(copyText).toHaveBeenCalledWith('auth/session.py:42');
    expect(await screen.findByText(strings.steps.copied)).toHaveAttribute('aria-live', 'polite');
  });

  it('is told apart from another of its name', () => {
    expect(chips(draw('`web/index.ts` calls `gateway/index.ts` and `App.tsx`'))).toEqual([
      'web/index.ts',
      'gateway/index.ts',
      'App.tsx',
    ]);
  });

  it('is not made of anything else that has a dot in it', () => {
    const container = draw('`refresh_token()` reads `process.env.HOME` on `docs.pytest.org`, `v1.2.3`, `Array.from`');
    expect(chips(container)).toEqual([]);
    expect([...container.querySelectorAll('code')].map((code) => code.textContent)).toEqual([
      'refresh_token()',
      'process.env.HOME',
      'docs.pytest.org',
      'v1.2.3',
      'Array.from',
    ]);
  });
});

describe('Chinese, which writes no spaces', () => {
  const strong = (container: HTMLElement): (string | null)[] =>
    [...container.querySelectorAll('strong')].map((words) => words.textContent);

  it('has its bold words bold next to a mark, on either side', () => {
    const container = draw('**原因：**两个**测试**共用一个时钟**（见下）**后面。\n\n这是**“同一个”**问题，*注意：*先停写入。');
    expect(strong(container)).toEqual(['原因：', '测试', '（见下）', '“同一个”']);
    expect(container.querySelector('em')).toHaveTextContent('注意：');
    expect(container.textContent).toBe('原因：两个测试共用一个时钟（见下）后面。\n这是“同一个”问题，注意：先停写入。');
  });

  it('has struck words struck the same way', () => {
    const container = draw('~~旧的：~~新的');
    expect(container.querySelector('del')).toHaveTextContent('旧的：');
    expect(container.textContent).toBe('旧的：新的');
  });

  it('keeps asterisks that are not emphasis, and code as it was written', async () => {
    const container = draw('`f(**参数：**选项)` 和 2 * 3，\\*星号，还有\n\n```py\nf(**参数：**选项)\n```');
    expect(strong(container)).toEqual([]);
    expect(container.querySelector('p')?.textContent).toBe('f(**参数：**选项) 和 2 * 3，*星号，还有');
    expect(container.querySelector('p > code')?.textContent).toBe('f(**参数：**选项)');
    await userEvent.click(screen.getByRole('button', { name: strings.chat.copyCode }));
    expect(copyText).toHaveBeenCalledWith('f(**参数：**选项)\n');
  });

  it('has code close up to the wide mark before it, which is half empty', () => {
    const container = draw('**位置：**`tokenOf()`，或者`idOf()`，看：`a.py`');
    expect([...container.querySelectorAll('code, .path')].map((code) => code.classList.contains('after-mark'))).toEqual([
      true,
      false,
      true,
    ]);
  });
});

describe('a link', () => {
  it('leads where it says', () => {
    draw('See [the docs](https://example.com/clock.py) and https://example.com/a.');
    for (const link of screen.getAllByRole('link')) {
      expect(link).toHaveAttribute('target', '_blank');
      expect(link).toHaveAttribute('rel', 'noreferrer noopener');
    }
    expect(screen.getAllByRole('link').map((link) => link.getAttribute('href'))).toEqual([
      'https://example.com/clock.py',
      'https://example.com/a',
    ]);
  });

  it('to a file is that file, since the page has nothing at that address', () => {
    const container = draw('See [session.py](auth/session.py#L42) and [the clock](tests/clock%20one.py).');
    expect(screen.queryByRole('link')).toBeNull();
    expect(chips(container)).toEqual(['session.py#L42', 'clock one.py']);
    expect(container).toHaveTextContent(/and the clock .*clock one\.py/);
  });
});

describe('a block of code', () => {
  const card = (container: HTMLElement): HTMLElement => container.querySelector('.code-card') as HTMLElement;
  const lines = (count: number): string => Array.from({ length: count }, (_, i) => `x${i + 1} = ${i + 1}`).join('\n');

  it('is headed by its language, and copied whole', async () => {
    const container = draw('```py\nimport os\n\nprint(os)\n```');
    expect(within(card(container)).getByText('Python')).toBeInTheDocument();
    expect(card(container).querySelector('.hljs-keyword')).toHaveTextContent('import');

    await userEvent.click(screen.getByRole('button', { name: strings.chat.copyCode }));

    expect(copyText).toHaveBeenCalledWith('import os\n\nprint(os)\n');
    expect(screen.getByRole('button', { name: strings.steps.copied })).toBeInTheDocument();
  });

  it('has its words in colour, but for the few that are meant to be plain', () => {
    const container = draw(
      [
        '```ts\n// Why\nexport const load = async (id: number): Promise<string> => fetch(`/a/${id}`);\n```',
        '```py\n@fixture\ndef clock(self):\n    return Clock(1, None, "a")\n```',
        '```json\n{ "retries": 3, "strict": true, "name": "web" }\n```',
        '```sh\n# Why\ncd "$HOME" && npm test\n```',
        '```html\n<a href="/x">x</a>\n```',
      ].join('\n\n'),
    );
    const marked = [...container.querySelectorAll('[class^="hljs-"]')].map((word) => word.classList[0] as string);
    const plain = new Set(['hljs-params', 'hljs-tag', 'hljs-punctuation', 'hljs-operator', 'hljs-property']);
    const kinds = [...new Set(marked)].filter((kind) => !plain.has(kind));
    const styles = readFileSync(join(process.cwd(), 'src', 'features', 'chat', 'syntax.css'), 'utf8');
    expect(kinds.length).toBeGreaterThan(10);
    expect(kinds.filter((kind) => !new RegExp(`\\.${kind}\\b`).test(styles))).toEqual([]);
  });

  it('is headed by the file its first line names', () => {
    const container = draw('```ts title="src/auth/session.ts"\nconst a = 1;\n```');
    expect(card(container).querySelector('.file-name')).toHaveTextContent('session.ts');
    // It is what the block is, not a way to it.
    expect(chips(container)).toEqual([]);
  });

  it('has only the copy button when nothing says what it is', () => {
    const container = draw('```\nplain `auth/session.py`\n```');
    expect(card(container)).toHaveClass('bare');
    expect(card(container).querySelector('.file-chip')).toBeNull();
    expect(card(container).querySelector('pre')).toHaveTextContent('plain `auth/session.py`');
  });

  it('is held at its beginning when it is long, until the reader asks for the rest', async () => {
    const container = draw(`\`\`\`py\n${lines(15)}\n\`\`\``);
    expect(card(container)).toHaveClass('held');
    const all = screen.getByRole('button', { name: strings.steps.openAll });
    expect(all).toHaveAttribute('aria-expanded', 'false');

    await userEvent.click(all);
    expect(card(container)).not.toHaveClass('held');
    await userEvent.click(screen.getByRole('button', { name: strings.common.showLess }));
    expect(card(container)).toHaveClass('held');
  });

  it('is drawn whole when it is not', () => {
    const container = draw(`\`\`\`py\n${lines(14)}\n\`\`\``);
    expect(card(container)).not.toHaveClass('held');
    expect(screen.queryByRole('button', { name: strings.steps.openAll })).toBeNull();
  });

  it('that is a change has its lines signed and counted', () => {
    const container = draw('```diff\n--- a/tests/conftest.py\n+++ b/tests/conftest.py\n@@ -1,2 +1,3 @@\n import os\n-a = 1\n+a = 2\n+b = 3\n```');
    expect(card(container).querySelector('.file-name')).toHaveTextContent('conftest.py');
    expect(card(container).querySelector('.code-card-aside')).toHaveTextContent('+2 −1');
    const drawn = [...container.querySelectorAll('.diff-line')].map((line) => `${line.className.split(' ')[1]}:${line.textContent?.replace('\n', '')}`);
    expect(drawn).toEqual(['same: import os', 'del:-a = 1', 'add:+a = 2', 'add:+b = 3']);
  });

  it('that has not been closed yet is a block already', () => {
    const container = draw('Here:\n\n```py\nimport os');
    expect(card(container)).toHaveTextContent('import os');
  });
});

describe('the rest of a reply', () => {
  it('has its tables in a box that scrolls, with the files in them', () => {
    const container = draw('| File | Lines |\n| --- | --- |\n| `auth/session.py` | 12 |');
    expect(container.querySelector('.md-table > table')).toBeInTheDocument();
    expect(chips(container)).toEqual(['session.py']);
  });

  it('keeps the number a list begins with, and what stands inside an item', () => {
    const container = draw('3. Run it:\n\n   ```sh\n   npm test\n   ```\n4. Read `a.py`\n   - nested');
    expect(container.querySelector('ol')).toHaveAttribute('start', '3');
    expect(container.querySelector('li .code-card')).toHaveTextContent('npm test');
    expect(container.querySelector('li li')).toHaveTextContent('nested');
  });

  it('gives the numbers of a list the room of its longest one, and a list inside it that of its own', () => {
    const steps = (count: number, indent = ''): string => `${indent}1. step\n`.repeat(count);
    const digits = (text: string): string[] =>
      [...draw(text).querySelectorAll('ol')].map((list) => list.style.getPropertyValue('--digits'));

    expect(digits(steps(9))).toEqual(['']);
    expect(digits(steps(10))).toEqual(['2']);
    expect(digits('98. a\n99. b\n100. c')).toEqual(['3']);
    expect(digits(steps(10) + steps(2, '    '))).toEqual(['2', '']);
    // One that says nothing has one, wherever it stands.
    const css = readFileSync(join(process.cwd(), 'src', 'features', 'chat', 'markdown.css'), 'utf8');
    expect(css).toMatch(/\n\.md ol \{\n {2}--digits: 1;/);
  });
});
