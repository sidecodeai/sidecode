import { useRef, type ReactNode } from 'react';
import { useWholeWords } from '../../../components/useWholeWords';
import { WholeWords } from '../../../components/WholeWords';
import { cx } from '../../../lib/cx';
import { foldLines } from '../../../lib/format';
import { strings } from '../../../strings';
import { useShownWhole } from '../openedSteps';
import { CopyButton } from './CopyButton';
import '../codeCard.css';

const FOLD_LINES = 20;

interface Props {
  text: string;
  /** The step is still writing it: all of it is drawn, with its end in view. */
  live?: boolean;
  /** Its lines go on where they do not fit: what a tool was given, not columns a program laid out. */
  wrap?: boolean;
  /** A command: its lines go on too, and end inside a word only where that word is longer than one. */
  command?: boolean;
  /** Sentences, in the letters sentences have. */
  prose?: boolean;
  /** What the button that copies it is called; without one there is none. */
  copyLabel?: string;
  /** Draws the text, where that is more than its letters. What is copied is the text. */
  draw?: (text: string) => ReactNode;
  /** Remembers under this name whether it is shown to its end (`openedSteps.ts`). */
  name?: string;
}

/** What a step printed, or what it was given: monospace unless it is prose, folded beyond 20 lines. */
export function OutputBox({
  text,
  live = false,
  wrap = false,
  command = false,
  prose = false,
  copyLabel,
  draw = asWritten,
  name,
}: Props) {
  const [whole, toggle] = useShownWhole(name);
  const { head, folded, total } = foldLines(text, FOLD_LINES);
  const shown = whole || live ? text : head;
  return (
    <div
      className={cx(
        'output-box',
        live && 'live',
        (wrap || command) && 'wrap',
        prose && 'prose',
        copyLabel !== undefined && 'copied-from',
      )}
    >
      {command ? <Command text={shown} /> : <pre className="scroll-thin">{draw(shown)}</pre>}
      {copyLabel === undefined ? null : <CopyButton text={text} label={copyLabel} />}
      {folded && !live ? (
        <button type="button" className="output-more" aria-expanded={whole} onClick={toggle}>
          {whole ? strings.common.showLess : strings.chat.showMoreLines(total)}
        </button>
      ) : null}
    </div>
  );
}

const asWritten = (text: string): string => text;

function Command({ text }: { text: string }) {
  const at = useRef<HTMLPreElement>(null);
  const held = useWholeWords(at, text);
  return (
    <pre ref={at} className="scroll-thin">
      <WholeWords text={text} held={held} />
    </pre>
  );
}
