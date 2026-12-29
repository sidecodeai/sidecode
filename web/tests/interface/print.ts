/**
 * JSON the way a person reads it: two spaces a level, and whatever fits on a
 * line on one line. The same value is always printed the same, so a file changes
 * only where an answer did.
 */

/** Wide enough for an event or a small case on a line of its own. */
const WIDTH = 160;

/** What nobody would see in the file, or would take for an ordinary space. */
const UNSEEN = /(?! )[\p{C}\p{Z}\p{DI}\u2800]/gu;

export const printed = (value: unknown): string => `${written(value, 0, 0)}\n`;

/** `used` is how much of its first line is taken by what stands before the value. */
function written(value: unknown, depth: number, used: number): string {
  const line = onOneLine(value);
  if (typeof value !== 'object' || value === null || used + line.length < WIDTH) return line;
  const indent = '  '.repeat(depth + 1);
  const lines = membersOf(value).map(
    ([label, member]) => `${indent}${label}${written(member, depth + 1, indent.length + label.length)}`,
  );
  const [open, close] = Array.isArray(value) ? ['[', ']'] : ['{', '}'];
  return `${open}\n${lines.join(',\n')}\n${'  '.repeat(depth)}${close}`;
}

function onOneLine(value: unknown): string {
  if (typeof value === 'string') return quoted(value);
  if (typeof value !== 'object' || value === null) return JSON.stringify(value);
  const members = membersOf(value).map(([label, member]) => `${label}${onOneLine(member)}`);
  if (Array.isArray(value)) return `[${members.join(', ')}]`;
  return members.length === 0 ? '{}' : `{ ${members.join(', ')} }`;
}

/** What is in a list or an object, each with what stands before it. */
function membersOf(value: object): (readonly [label: string, member: unknown])[] {
  if (Array.isArray(value)) return value.map((member: unknown) => ['', member]);
  return Object.entries(value).map(([key, member]) => [`${quoted(key)}: `, member]);
}

const quoted = (text: string): string => JSON.stringify(text).replace(UNSEEN, escaped);

/** One escape for each UTF-16 unit, as JSON has it. */
const escaped = (character: string): string =>
  character
    .split('')
    .map((unit) => `\\u${unit.charCodeAt(0).toString(16).padStart(4, '0')}`)
    .join('');
