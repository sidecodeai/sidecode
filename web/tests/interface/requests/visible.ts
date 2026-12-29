/** Texts a person decides on, with nothing hidden in them. */
import { createElement } from 'react';
import { VisibleText } from '../../../src/features/chat/cards/VisibleText';
import { textRuns } from '../../../src/features/chat/cards/textRuns';
import { onPage } from '../drawn';

interface Question {
  readonly name: string;
  readonly text: string;
}

export function runsOf({ text }: Question): object {
  const runs = textRuns(text);
  const { en: drawn } = onPage(createElement(VisibleText, { text }), (page) => page.textContent);
  if (drawn !== runs.map((run) => run.text).join('')) throw new Error(`The app draws "${drawn}"`);
  return { runs: runs.map((run) => ({ text: run.text, hidden: run.hidden || undefined })) };
}

const plain: readonly Question[] = [
  { name: 'nothing', text: '' },
  { name: 'plain words, line breaks and tabs', text: "cd web &&\n\tnpm test -- 'a b'\r\n# 重跑一遍" },
  { name: 'an emoji', text: '✅ done' },
  { name: 'an emoji and the mark that gives it its colours', text: '⚠️ careful' },
  { name: 'an emoji of two', text: '👩‍💻 at work' },
  { name: 'an emoji of two, the first with that mark', text: '❤️‍🔥 at last' },
  { name: 'an emoji of four', text: '👨‍👩‍👧‍👦 at home' },
  { name: 'an emoji with the colour of a skin', text: '👍🏽' },
  { name: 'a flag', text: '🇯🇵 build' },
  { name: 'a digit on a key', text: '1️⃣ first' },
];

const hidden: readonly Question[] = [
  { name: 'a zero-width space', text: 'rm\u200b -rf' },
  { name: 'a right-to-left override', text: 'cat \u202egpj.sh' },
  { name: 'an isolate', text: '\u2066x\u2069' },
  { name: 'a carriage return that would draw over the line', text: 'echo ok\rrm -rf ~' },
  { name: 'an escape sequence', text: '\u001b[2Kls' },
  { name: 'a backspace', text: 'ab\bc' },
  { name: 'a line separator', text: 'a\u2028b' },
  { name: 'a space that is not a space', text: 'rm\u00a0-rf' },
  { name: 'a letter that draws nothing', text: 'a\u3164b' },
  { name: 'a blank Braille cell', text: 'a\u2800b' },
  { name: 'a tag character, past the first plane', text: 'a\u{e0041}b' },
  { name: 'the mark that joins emoji, between letters', text: 'a\u200db' },
  { name: 'the mark that colours emoji, after a letter', text: 'a\ufe0fb' },
  { name: 'two in a row', text: 'a\u200b\u200bb' },
];

export const texts: readonly Question[] = [...plain, ...hidden];
