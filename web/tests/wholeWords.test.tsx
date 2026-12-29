/**
 * A command is read to decide on it, and "--" at the end of a line with "junitxml" under it reads
 * as two arguments. So a line of one ends between two words, and inside a word only where that word
 * alone is longer than the line. A sentence that has a command in it keeps to the same.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { useRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render } from '@testing-library/react';
import { useWholeWords } from '../src/components/useWholeWords';
import { WholeSentence } from '../src/components/WholeSentence';
import { WholeWords } from '../src/components/WholeWords';
import { linesEndInside } from './lineEnds';
import { resized, stubResizeObserver } from './resizes';

function Command({ text }: { text: string }) {
  const at = useRef<HTMLPreElement>(null);
  const held = useWholeWords(at, text);
  return (
    <pre ref={at}>
      <WholeWords text={text} held={held} />
    </pre>
  );
}

const COMMAND = 'uv run pytest tests/auth --shard "$shard/4" --junitxml "out/junit-$shard.xml" &';

const drawn = () => document.querySelector<HTMLElement>('pre, .whole-sentence')!;
/** The words no line can end inside of, in the order they are read. */
const whole = () => [...drawn().querySelectorAll('.word-whole')].map((word) => word.textContent);
/** How often the browser was asked where a word stands. */
const asked = () => vi.mocked(Range.prototype.getClientRects).mock.calls.length;

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('a command that goes on where it does not fit', () => {
  it('is one running text while every line of it ends between two words', () => {
    linesEndInside();
    render(<Command text={COMMAND} />);
    expect([...drawn().childNodes].map((node) => node.nodeValue)).toEqual([COMMAND]);
  });

  it('keeps the word whole that a line would end inside of, and every later one, which moves with it', () => {
    linesEndInside('--junitxml');
    render(<Command text={COMMAND} />);
    // A single sign cannot be cut, nor can a word of letters alone.
    expect(whole()).toEqual(['--junitxml', '"out/junit-$shard.xml"']);
    // What is read out, searched and copied is the command, and no word is announced as a part of its own.
    expect(drawn().textContent).toBe(COMMAND);
    for (const word of drawn().children) expect(word).toHaveAttribute('role', 'none');
  });

  it('starts anew on every line as it was written, and keeps its blanks', () => {
    linesEndInside('--two', '--four');
    const text = 'a --one  b --two\n\n\tc --three d --four \\\n';
    render(<Command text={text} />);
    expect(whole()).toEqual(['--two', '--four']);
    expect(drawn().textContent).toBe(text);
  });

  it('knows no blank but those a shell knows', () => {
    linesEndInside('b\u00a0-rf');
    render(<Command text={'a b\u00a0-rf c'} />);
    expect(whole()).toEqual(['b\u00a0-rf']);
  });

  it('leaves the first word of a line beside its indent, which would stand on a line alone', () => {
    linesEndInside('--env-file=/srv/gateway/production.env');
    render(<Command text={'docker run \\\n  --env-file=/srv/gateway/production.env --rm'} />);
    expect(document.querySelector('.word-first')).toHaveTextContent('--env-file=/srv/gateway/production.env');
    expect(whole()).toEqual(['--rm']);
  });

  it('is looked through once for each width it has', () => {
    stubResizeObserver();
    const width = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(600);
    linesEndInside('--junitxml');
    render(<Command text={COMMAND} />);
    const once = asked();
    // Higher by a line, now that a word has gone to the next one, but as wide.
    resized(drawn());
    expect(asked()).toBe(once);

    width.mockReturnValue(300);
    linesEndInside('"$shard/4"');
    resized(drawn());
    expect(whole()).toEqual(['"$shard/4"', '--junitxml', '"out/junit-$shard.xml"']);
    expect(drawn().textContent).toBe(COMMAND);
  });

  it('is looked through again when its letters grow', () => {
    stubResizeObserver();
    linesEndInside();
    render(<Command text={COMMAND} />);
    expect(whole()).toEqual([]);
    drawn().style.fontSize = '26px';
    linesEndInside('--junitxml');
    resized(drawn());
    expect(whole()).toEqual(['--junitxml', '"out/junit-$shard.xml"']);
  });

  it('is left to the browser when it is so long that going through its words would hold up the page', () => {
    linesEndInside('--junitxml');
    const long = `${COMMAND}\n`.repeat(500);
    render(<Command text={long} />);
    expect(asked()).toBe(0);
    expect([...drawn().childNodes].map((node) => node.nodeValue)).toEqual([long]);
  });

  it('begins from nothing with another command', () => {
    linesEndInside('--junitxml');
    const { rerender } = render(<Command text={COMMAND} />);
    rerender(<Command text="git push --force-with-lease origin main" />);
    expect(whole()).toEqual([]);
    expect(drawn().textContent).toBe('git push --force-with-lease origin main');
  });

  it('is cut at the very edge, and only in a word longer than the line', () => {
    const css = readFileSync(join(process.cwd(), 'src/components/wholeWords.css'), 'utf8');
    expect(css).toMatch(/\.word-whole \{\s*display: inline-block;\s*max-width: 100%;/);
    // Not `word-break`: Safari then lets a run of slashes or quotes out of the box, where it is cut off.
    expect(css).toMatch(/line-break: anywhere;/);
    expect(css).not.toMatch(/word-break|nowrap|overflow/);
  });
});

describe('a sentence with a command in it', () => {
  it('keeps the words of the command whole, and stays one text where none is cut', () => {
    const text = 'Run rc-client codex setup on mac-studio-office and start Codex again.';
    linesEndInside();
    const { unmount } = render(<WholeSentence text={text} />);
    expect(drawn().childNodes).toHaveLength(1);
    unmount();

    linesEndInside('rc-client');
    render(<WholeSentence text={text} />);
    // As in a command, every later word goes with it that a line could end inside of.
    expect(whole()).toEqual(['rc-client', 'mac-studio-office', 'again.']);
    expect(drawn().textContent).toBe(text);
  });

  it('may end a line beside any Chinese character, which no blank would let it do', () => {
    const text = '在 mac-studio-office 上运行 rc-client codex setup，然后不带命令行选项重新打开 Codex（终端里）。';
    linesEndInside('setup，然后不带命令行选项重新打开', 'Codex（终端里）。', 'rc-client');
    render(<WholeSentence text={text} />);
    expect(whole()).toEqual(['rc-client']);
    expect(drawn().textContent).toBe(text);
  });
});
