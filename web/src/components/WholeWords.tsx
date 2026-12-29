/**
 * Text whose lines end between two words, and inside a word only where that word alone is longer
 * than the line: a command, in which "--" at the end of a line and "junitxml" under it would read as
 * two arguments. A word to keep whole (`useWholeWords`) stands in an element of its own, as does
 * every later one on its line as it was written, since those move with it. No text is added, so what
 * is read out and what is copied is the text to the letter.
 */
import { Fragment, type ReactNode } from 'react';
import { canBeCut, WORDS } from './cutWords';
import './wholeWords.css';

interface Props {
  text: string;
  held: ReadonlySet<number>;
  /** How many words come before this text in the one `held` counts them in. */
  from?: number;
  /** What counts as one (`cutWords.ts`). */
  words?: RegExp;
  /** Draws a stretch of the text, where that is more than its letters. */
  draw?: (text: string) => ReactNode;
}

export function WholeWords({ text, held, from = 0, words = WORDS, draw = asWritten }: Props) {
  return stretches(text, words, held, from).map(({ text: stretch, word }, index) =>
    word ? (
      <span key={index} role="none" className={word}>
        {draw(stretch)}
      </span>
    ) : (
      <Fragment key={index}>{draw(stretch)}</Fragment>
    ),
  );
}

const asWritten = (text: string): string => text;

interface Stretch {
  text: string;
  /** The class of a word that is kept whole; the running text between two has none. */
  word?: 'word-whole' | 'word-first';
}

function stretches(text: string, words: RegExp, held: ReadonlySet<number>, from: number): Stretch[] {
  const found: Stretch[] = [];
  let place = from;
  let running = 0;
  let end = 0;
  let first = true;
  let keeping = false;
  for (const { 0: word, index } of text.matchAll(words)) {
    if (text.slice(end, index).includes('\n')) {
      first = true;
      keeping = false;
    }
    end = index + word.length;
    keeping ||= held.has(place);
    if (keeping && canBeCut(word)) {
      found.push({ text: text.slice(running, index) }, { text: word, word: first ? 'word-first' : 'word-whole' });
      running = end;
    }
    place += 1;
    first = false;
  }
  return [...found, { text: text.slice(running) }];
}
