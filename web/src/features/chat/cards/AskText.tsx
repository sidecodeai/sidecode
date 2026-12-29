import { useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { WORDS } from '../../../components/cutWords';
import { useWholeWords } from '../../../components/useWholeWords';
import { WholeWords } from '../../../components/WholeWords';
import { cx } from '../../../lib/cx';
import { strings } from '../../../strings';
import { useDrawnLines } from './useDrawnLines';
import { VisibleText } from './VisibleText';

/** As many lines as are drawn at first; the stylesheet cuts the text at the same height. */
const FOLD_LINES = 8;

interface Props {
  text: string;
  /** Stands between the text and the button that shows the rest of it. */
  children?: ReactNode;
}

/**
 * What a person decides on, letter for letter: a command, or something a tool
 * was given. A long one is folded, and says so and how long it is, because what
 * is out of sight may be the part that matters.
 */
export function AskText({ text, children }: Props) {
  const drawn = useRef<HTMLPreElement>(null);
  const held = useWholeWords(drawn, text);
  const lines = useDrawnLines(drawn, text, held);
  const [open, setOpen] = useState(false);
  return (
    <>
      {/* The words of a command run left to right in any language. */}
      <pre ref={drawn} className={cx('ask-text', !open && 'folded')} dir="ltr">
        {writtenLines(text).map(({ line, from }, index) => (
          <span key={index} className="ask-line" style={hang(line)}>
            <WholeWords text={line} held={held} from={from} draw={visible} />
            {'\n'}
          </span>
        ))}
      </pre>
      {children}
      {lines > FOLD_LINES ? (
        <button type="button" className="ask-more" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? strings.common.showLess : strings.chat.showMoreLines(lines)}
        </button>
      ) : null}
    </>
  );
}

const visible = (text: string): ReactNode => <VisibleText text={text} />;

/** The lines as they were written, each with how many words come before it. */
function writtenLines(text: string): { line: string; from: number }[] {
  const lines = text.replace(/\r?\n$/, '').split(/\r?\n/);
  let words = 0;
  return lines.map((line) => {
    const from = words;
    words += line.match(WORDS)?.length ?? 0;
    return { line, from };
  });
}

/**
 * What a line wraps into is set in two characters further than the line itself,
 * so it never passes for a line of its own.
 */
function hang(line: string): CSSProperties {
  const indent = /^[ \t]*/.exec(line)?.[0].length ?? 0;
  return { '--hang': `${Math.min(indent, MAX_INDENT) + 2}ch` } as CSSProperties;
}

/** How deep an indent is followed: a phone has room for little more. */
const MAX_INDENT = 12;
