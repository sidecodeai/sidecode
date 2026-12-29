import { describe, expect, it } from 'vitest';
import { textRuns } from '../src/features/chat/cards/textRuns';

/** The runs as one string, what was hidden in brackets. */
const drawn = (text: string): string =>
  textRuns(text)
    .map((run) => (run.hidden ? `[${run.text}]` : run.text))
    .join('');

describe('text for a person deciding on it', () => {
  it('leaves plain words, line breaks and tabs alone', () => {
    const text = "cd web &&\n\tnpm test -- 'a b'\r\n# 重跑一遍";
    expect(textRuns(text)).toEqual([{ text, hidden: false }]);
    expect(textRuns('')).toEqual([]);
  });

  it.each([
    ['a zero-width space', 'rm\u200b -rf', 'rm[U+200B] -rf'],
    ['a right-to-left override', 'cat \u202egpj.sh', 'cat [U+202E]gpj.sh'],
    ['an isolate', '\u2066x\u2069', '[U+2066]x[U+2069]'],
    ['a carriage return that would draw over the line', 'echo ok\rrm -rf ~', 'echo ok[U+000D]rm -rf ~'],
    ['an escape sequence', '\u001b[2Kls', '[U+001B][2Kls'],
    ['a backspace', 'ab\bc', 'ab[U+0008]c'],
    ['a line separator', 'a\u2028b', 'a[U+2028]b'],
    ['a space that is not a space', 'rm\u00a0-rf', 'rm[U+00A0]-rf'],
    ['a letter that draws nothing', 'a\u3164b', 'a[U+3164]b'],
    ['a blank Braille cell', 'a\u2800b', 'a[U+2800]b'],
    ['a tag character, past the first plane', 'a\u{e0041}b', 'a[U+E0041]b'],
    ['half a surrogate pair', 'a\ud83db', 'a[U+D83D]b'],
  ])('names %s', (_, text, expected) => {
    expect(drawn(text)).toBe(expected);
  });

  it('keeps an emoji whole, with the marks that hold it together', () => {
    for (const text of ['✅ done', '⚠️ careful', '👩‍💻 at work', '👍🏽', '1️⃣ first']) {
      expect(drawn(text)).toBe(text);
    }
  });

  it('names those same marks anywhere else', () => {
    expect(drawn('a\u200db')).toBe('a[U+200D]b');
    expect(drawn('a\ufe0fb')).toBe('a[U+FE0F]b');
  });
});
