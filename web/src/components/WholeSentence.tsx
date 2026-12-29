import { useRef } from 'react';
import { SENTENCE_WORDS } from './cutWords';
import { useWholeWords } from './useWholeWords';
import { WholeWords } from './WholeWords';

/** A sentence with a command in it for somebody to type: a line ends inside none of its words either. */
export function WholeSentence({ text }: { text: string }) {
  const at = useRef<HTMLSpanElement>(null);
  const held = useWholeWords(at, text, SENTENCE_WORDS);
  return (
    <span ref={at} className="whole-sentence">
      <WholeWords text={text} held={held} words={SENTENCE_WORDS} />
    </span>
  );
}
