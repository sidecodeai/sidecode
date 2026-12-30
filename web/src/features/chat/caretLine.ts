/**
 * Where the caret stands among the lines of the field as they are drawn, wrapped ones counted, which
 * decides whose key Up and Down are (`goesToHistory`). A line break in the words settles most of it. For
 * the rest the lines are measured: a textarea tells where its caret is among the letters and never
 * where that is drawn, so a twin says it, which exists only for the measurement.
 */
import type { Caret } from '../../stores/inputHistory';

/** What of its look decides where a line of the field ends; the browser or `base.css` gives a textarea its own. */
const SETS_THE_LINES = [
  'font-family',
  'font-size',
  'font-style',
  'font-weight',
  'font-stretch',
  'font-variant',
  'font-kerning',
  'font-feature-settings',
  'letter-spacing',
  'word-spacing',
  'line-height',
  'text-indent',
  'text-transform',
  'text-rendering',
  'text-autospace',
  'text-spacing-trim',
  'text-wrap',
  'white-space',
  'overflow-wrap',
  'word-break',
  'line-break',
  'tab-size',
];

/** What a press of an arrow key goes by; the lines are measured only once they are asked for. */
export function caretIn(
  field: HTMLTextAreaElement,
  held: Pick<KeyboardEvent, 'shiftKey' | 'altKey' | 'ctrlKey' | 'metaKey'>,
  shown: boolean,
): Caret {
  const { value, selectionStart, selectionEnd } = field;
  return {
    shown,
    get first() {
      return isOnFirstLine(field);
    },
    get last() {
      return isOnLastLine(field);
    },
    end: selectionStart === value.length,
    selected: selectionStart !== selectionEnd,
    modified: held.shiftKey || held.altKey || held.ctrlKey || held.metaKey,
  };
}

function isOnFirstLine(field: HTMLTextAreaElement): boolean {
  const [before, after] = aroundCaret(field);
  if (before.includes('\n')) return false;
  if (before === '') return true;
  const { first, caret } = linesOf(field, before, after.split('\n', 1)[0] ?? '');
  return !isUnder(caret, first);
}

function isOnLastLine(field: HTMLTextAreaElement): boolean {
  const [before, after] = aroundCaret(field);
  if (after.includes('\n')) return false;
  if (after === '') return true;
  const { caret, last } = linesOf(field, before.slice(before.lastIndexOf('\n') + 1), after);
  return !isUnder(last, caret);
}

const aroundCaret = ({ value, selectionStart: at }: HTMLTextAreaElement): [string, string] => [
  value.slice(0, at),
  value.slice(at),
];

/** Lines of a paragraph; one is not there where nothing is laid out. */
interface Lines {
  first: DOMRect | undefined;
  /** The one the caret is drawn on. */
  caret: DOMRect | undefined;
  last: DOMRect | undefined;
}

const isUnder = (line: DOMRect | undefined, other: DOMRect | undefined): boolean =>
  line !== undefined && other !== undefined && line.top > other.top + other.height / 2;

/** The lines the paragraph with the caret in it is drawn on. */
function linesOf(field: HTMLTextAreaElement, before: string, after: string): Lines {
  const twin = twinOf(field);
  const words = document.createTextNode(before + after);
  twin.append(words);
  field.after(twin);
  const over = drawn(words, 0, before.length);
  const from = drawn(words, before.length, before.length + after.length);
  twin.remove();
  // Where a line ends at the caret it is drawn at the head of the next one, but before the blank that ends a line.
  const staysBehind = after === '' || /^\s/.test(after);
  const caret = (staysBehind ? over.at(-1) : from[0]) ?? from[0] ?? over.at(-1);
  return { first: over[0] ?? from[0], caret, last: from.at(-1) ?? over.at(-1) };
}

/** The boxes a stretch of the words is drawn in, a line each. */
function drawn(words: Text, start: number, end: number): DOMRect[] {
  const range = document.createRange();
  range.setStart(words, start);
  range.setEnd(words, end);
  return [...range.getClientRects()].filter(({ width }) => width > 0);
}

/** An empty box beside the field that breaks its lines where the field does. */
function twinOf(field: HTMLTextAreaElement): HTMLElement {
  const look = getComputedStyle(field);
  const twin = document.createElement('div');
  twin.setAttribute('aria-hidden', 'true');
  for (const name of SETS_THE_LINES) twin.style.setProperty(name, look.getPropertyValue(name));
  Object.assign(twin.style, {
    position: 'absolute',
    visibility: 'hidden',
    // A scroll bar that takes room has it from the words.
    width: `${(Number.parseFloat(look.width) || 0) - (field.offsetWidth - field.clientWidth)}px`,
  });
  return twin;
}
