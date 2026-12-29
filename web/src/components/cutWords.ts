/**
 * The words of a text on screen that a line ends inside of. A browser ends one after a "-" or a "/",
 * and between two Chinese characters, as readily as at a blank, and no stylesheet can ask where it
 * did; the browser itself is asked where it put each word.
 */

/** What stands between two blanks. A shell knows no others: any other space is part of a word to it. */
export const WORDS = /[^ \t\n]+/g;

/**
 * The same in a sentence. A line of one may end beside any Chinese character or mark, so a word ends
 * there too: a clause has no blank in it, and would go to the next line whole.
 */
export const SENTENCE_WORDS = /[^\s\p{Script=Han}\u3000-\u303f\uff00-\uffef]+/gu;

/** Whether a line can end inside the word: letters and digits hold together, a sign beside something does not. */
export const canBeCut = (word: string): boolean => /\W.|.\W/su.test(word);

/** The `words` of the element that stand on more than one line, each by its place among all of them. */
export function cutWords(element: Element, words: RegExp): number[] {
  const find = finder(element);
  const range = document.createRange();
  const found = [...(element.textContent ?? '').matchAll(words)];
  return found.flatMap(({ 0: word, index }, place) => {
    if (!canBeCut(word)) return [];
    const [first, start] = find(index);
    const [last, end] = find(index + word.length - 1);
    range.setStart(first, start);
    range.setEnd(last, end + 1);
    return hasSecondLine(range) ? [place] : [];
  });
}

/** Finds the text node a character of the element's text stands in, and where in it. It is asked in reading order. */
function finder(element: Element): (character: number) => [Text, number] {
  const texts = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  let text = texts.nextNode() as Text;
  let before = 0;
  return (character) => {
    while (character >= before + text.length) {
      before += text.length;
      text = texts.nextNode() as Text;
    }
    return [text, character - before];
  };
}

function hasSecondLine(range: Range): boolean {
  const [first, ...rest] = [...range.getClientRects()].filter((rect) => rect.width > 0);
  return first !== undefined && rest.some((rect) => rect.top > first.top + first.height / 2);
}
