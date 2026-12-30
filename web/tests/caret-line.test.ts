/**
 * On which of the field's lines the caret is. jsdom lays nothing out, so the twin that is measured is
 * given lines of ten letters here, broken as a browser breaks a word that is longer than its line.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { caretIn } from '../src/features/chat/caretLine';

const LETTERS = 10;
const LINE = 24;
const NO_KEY = { shiftKey: false, altKey: false, ctrlKey: false, metaKey: false };

let field: HTMLTextAreaElement;
let rects: ReturnType<typeof vi.spyOn>;

/** The caret at the bar in the words, and the other end of a selection at a second one. */
function at(marked: string) {
  const [before = '', selected = '', after] = marked.split('|');
  field.value = before + selected + (after ?? '');
  field.setSelectionRange(before.length, before.length + (after === undefined ? 0 : selected.length));
  const { first, last, end, selected: isSelected } = caretIn(field, NO_KEY, false);
  return { first, last, end, selected: isSelected };
}

beforeEach(() => {
  field = document.createElement('textarea');
  document.body.append(field);
  rects = vi.spyOn(Range.prototype, 'getClientRects').mockImplementation(function lines(this: Range) {
    const { startOffset: start, endOffset: end } = this;
    if (start === end) return [] as unknown as DOMRectList;
    const from = Math.floor(start / LETTERS);
    const count = Math.floor((end - 1) / LETTERS) - from + 1;
    return Array.from(
      { length: count },
      (_, line) => new DOMRect(0, (from + line) * LINE, 80, 18),
    ) as unknown as DOMRectList;
  });
});

afterEach(() => {
  field.remove();
  vi.restoreAllMocks();
});

describe('the line of the caret', () => {
  it.each([
    ['in an empty field', '|', true, true],
    ['before the first letter', '|one', true, true],
    ['behind the last letter of one line', 'one|', true, true],
    ['on the first of two', 'one|\ntwo', true, false],
    ['on the second of two', 'one\n|two', false, true],
    ['on the one between', 'one\nt|wo\nthree', false, false],
    ['on an empty last one', 'one\n|', false, true],
  ])('is known by the line breaks %s', (_, words, first, last) => {
    expect(at(words)).toMatchObject({ first, last });
  });

  it.each([
    ['on the first', 'abcde|fghijklmnopqrstuvwxy', true, false],
    ['on the one between', 'abcdefghijklm|nopqrstuvwxy', false, false],
    ['on the last', 'abcdefghijklmnopqrstuv|wxy', false, true],
    ['before the first letter of all', '|abcdefghijklmnopqrstuvwxy', true, false],
    ['behind the last letter of all', 'abcdefghijklmnopqrstuvwxy|', false, true],
    ['at the head of the second', 'abcdefghij|klmnopqrstuvwxy', false, false],
    ['before the blank that ends the first', 'abcdefghij| lmnopqrstuvwxy', true, false],
  ])('is measured where the words wrap: %s', (_, words, first, last) => {
    expect(at(words)).toMatchObject({ first, last });
  });

  it('is measured in the paragraph of the caret alone', () => {
    expect(at('one\nabcdefghijklm|nop')).toMatchObject({ first: false, last: true });
    expect(at('abc|defghijklmnop\none')).toMatchObject({ first: true, last: false });
  });

  it('is not measured where a line break has said it, and leaves no twin behind', () => {
    at('one\nt|wo\nthree');
    expect(rects).not.toHaveBeenCalled();
    at('abcdefghijklm|nopqrstuvwxy');
    expect(rects).toHaveBeenCalled();
    expect(document.body.children).toHaveLength(1);
  });
});

describe('what else a press goes by', () => {
  it('tells the end of the words and a selection', () => {
    expect(at('one|')).toMatchObject({ end: true, selected: false });
    expect(at('o|ne')).toMatchObject({ end: false, selected: false });
    expect(at('o|n|e')).toMatchObject({ selected: true });
  });

  it.each(['shiftKey', 'altKey', 'ctrlKey', 'metaKey'])('tells that %s is held', (key) => {
    expect(caretIn(field, { ...NO_KEY, [key]: true }, false).modified).toBe(true);
    expect(caretIn(field, NO_KEY, false).modified).toBe(false);
  });
});
