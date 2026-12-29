/**
 * Which words of a text to keep whole (`WholeWords`): those a line would end inside of, by their
 * places among all its words. Keeping a word whole takes an element of its own, and a text cut up
 * into elements is read out in as many pieces and is not found by two of its words at once. So a
 * text that fits, or ends every line between two words, stays the one text it is.
 */
import { useLayoutEffect, useState, type RefObject } from 'react';
import { cutWords, WORDS } from './cutWords';

/**
 * A longer text breaks as the browser has it: asking where each of its words stands would hold up
 * the page. A command comes with half of this (`PROTOCOL.md` 2.6) until all of it is asked for.
 */
const LONGEST = 16 * 1024;

interface Held {
  text: string;
  words: ReadonlySet<number>;
}

const NONE: ReadonlySet<number> = new Set();

/** `ref` is on the element that `WholeWords` draws `text` in, with the same `words`. */
export function useWholeWords(
  ref: RefObject<HTMLElement | null>,
  text: string,
  words: RegExp = WORDS,
): ReadonlySet<number> {
  const [held, setHeld] = useState<Held>({ text, words: NONE });
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element || text.length > LONGEST) return;
    let looked = '';
    // One look is enough at any one width: a word that is kept whole moves only those after it on
    // its line, which are kept whole with it.
    const look = (): void => {
      const room = roomIn(element);
      if (room === looked) return;
      looked = room;
      const cut = cutWords(element, words);
      setHeld((now) => holding(now, text, cut));
    };
    look();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(look);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref, text, words]);
  return held.text === text ? held.words : NONE;
}

/** How wide the lines are and how large their letters, on which it rests where they end. */
const roomIn = (element: HTMLElement): string =>
  `${element.clientWidth}px at ${getComputedStyle(element).fontSize}`;

/** What was kept whole at one width is at every other: where the word fits, it makes no difference. */
function holding(now: Held, text: string, cut: readonly number[]): Held {
  const words = now.text === text ? now.words : NONE;
  return cut.every((place) => words.has(place)) ? now : { text, words: new Set([...words, ...cut]) };
}
