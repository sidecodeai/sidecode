/** One quiet line of a transcript, and the sentences it is written with. */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { Extra, HintRow, Obj, phrase } from '../src/components/HintRow';
import { stringTables } from '../src/strings';

const zh = stringTables['zh-Hans'];
const { en } = stringTables;

const icon = <svg />;

describe('a hint row', () => {
  it('is a plain line when there is nothing to press it for', () => {
    const { container } = render(<HintRow icon={icon}>Thinking</HintRow>);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(container.querySelector('.hint-chevron')).toBeNull();
    expect(container.querySelector('.hint-row')).toHaveTextContent('Thinking');
  });

  it('is a button that says whether it is open, with a chevron, when it opens something', async () => {
    const onToggle = vi.fn();
    const row = (expanded: boolean) => (
      <HintRow icon={icon} onToggle={onToggle} expanded={expanded}>
        Read <Obj>session.py</Obj>
      </HintRow>
    );
    const { container, rerender } = render(row(false));
    const button = screen.getByRole('button', { name: 'Read session.py' });
    expect(button).toHaveAttribute('aria-expanded', 'false');
    expect(container.querySelector('.hint-chevron')).not.toBeNull();

    await userEvent.click(button);
    expect(onToggle).toHaveBeenCalledTimes(1);
    rerender(row(true));
    expect(button).toHaveAttribute('aria-expanded', 'true');

    button.focus();
    await userEvent.keyboard('{Enter}');
    expect(onToggle).toHaveBeenCalledTimes(2);
  });

  it('is a button with nothing to open when it only does something', async () => {
    const onClick = vi.fn();
    const { container } = render(
      <HintRow icon={icon} onClick={onClick}>
        <Obj>gateway</Obj>
      </HintRow>,
    );
    const button = screen.getByRole('button', { name: 'gateway' });
    expect(button).not.toHaveAttribute('aria-expanded');
    expect(container.querySelector('.hint-chevron')).toBeNull();
    await userEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('puts a dot before what it adds, and reddens a failure but not its dot', () => {
    const { container } = render(
      <HintRow icon={icon}>
        Ran <Obj>pytest</Obj>
        <Extra bad>2 failed</Extra>
      </HintRow>,
    );
    expect(container.querySelector('.hint-extra')?.textContent).toBe(' · 2 failed');
    expect(container.querySelector('.hint-bad')?.textContent).toBe('2 failed');
  });

  it('cuts the object short in its own place, and nothing that follows it', () => {
    const sheet = readFileSync(join(process.cwd(), 'src', 'components', 'hintRow.css'), 'utf8');
    const rule = (selector: string) => sheet.slice(sheet.indexOf(`\n${selector} {`)).split('}')[0] ?? '';
    expect(rule('.hint-words')).toMatch(/display: flex;/);
    expect(rule('.hint-obj')).toMatch(/flex: 0 1 auto;[\s\S]*min-width: 0;[\s\S]*text-overflow: ellipsis;/);
    expect(rule('.hint-extra')).toMatch(/flex: none;/);
  });
});

describe('a sentence with gaps', () => {
  const text = (template: string, parts: Parameters<typeof phrase>[1]): string | null => {
    const { container } = render(<p>{phrase(template, parts)}</p>);
    return container.textContent;
  };

  it('is spaced exactly as its template is, in either language', () => {
    const file = <Obj>session.py</Obj>;
    const files = { a: file, b: <Obj>conftest.py</Obj>, n: 4, more: 3 };
    expect(text(zh.steps.done.read.many, files)).toBe('读了 session.py 等 4 个文件');
    expect(text(en.steps.done.read.many, files)).toBe('Read session.py and 3 more files');
    expect(text(zh.steps.done.edit.two, files)).toBe('改了 session.py 和 conftest.py');
    expect(text(en.start.lead, { a: 'mac-studio', b: '~/dev' })).toBe('Starting on mac-studio in ~/dev');
  });

  it('keeps words and numbers as one run of text, and each node in its place', () => {
    const file = <Obj>session.py</Obj>;
    const [before, node, after, ...rest] = phrase('读了 {a} 等 {n} 个文件', { a: file, n: 4 });
    expect(before).toBe('读了 ');
    expect(node).toHaveProperty('props.children', file);
    expect(after).toBe(' 等 4 个文件');
    expect(rest).toEqual([]);
    expect(phrase('更新了待办', {})).toEqual(['更新了待办']);
  });

  it('leaves a gap empty when nothing was given for it', () => {
    expect(text('Read {a}', {})).toBe('Read ');
  });
});
