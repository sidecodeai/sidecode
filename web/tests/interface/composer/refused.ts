/** A message that was refused comes back to a draft, which may have been written on since. */
import { MAX_ATTACHMENTS, type AttachmentDraft } from '../../../src/features/chat/attachments';
import { bringsTooMany, refill, type Held, type Sent } from '../../../src/stores/returned';

interface Brought {
  readonly words: string;
  readonly files: number;
}

interface Question extends Brought {
  readonly name: string;
  /** What refused sends brought back before, if the words begin with it or did once. */
  readonly returned?: string;
  /** `command`: it was a slash command. */
  readonly send: Brought & { readonly command?: true };
}

const FIRST = 'fix the flaky test';
const SECOND = 'and the slow one';
const THIRD = 'and all the others';
const NEWER = 'what does CI say?';
const behind = (...pieces: string[]): string => pieces.join('\n\n');

const COMMAND = '/compact keep the plan';

/** One that had these words and as many files. */
const sent = (words: string, files = 0): Brought => ({ words, files });
const command = { ...sent(COMMAND), command: true } as const;

export const refused: readonly Question[] = [
  { name: 'to an empty field', words: '', files: 0, send: sent(FIRST, 1) },
  { name: 'in front of newer words', words: NEWER, files: 0, send: sent(FIRST) },
  { name: 'beside newer files', words: '', files: 2, send: sent(FIRST, 1) },
  { name: 'with files, to newer words with files of their own', words: NEWER, files: 2, send: sent(FIRST, 1) },
  { name: 'with files alone, to an empty field', words: '', files: 0, send: sent('', 2) },
  { name: 'with files alone, to newer words', words: NEWER, files: 1, send: sent('', 2) },
  { name: 'in several lines, in front of several', words: 'one\n\ntwo\n', files: 0, send: sent('- a\n- b\n\nboth') },
  { name: 'in front of the very same words, typed again', words: FIRST, files: 0, send: sent(FIRST) },
  { name: 'to a field of blanks alone', words: ' \n  ', files: 0, send: sent(FIRST) },
  { name: 'in another script', words: '再看看 CI', files: 0, send: sent('修复不稳定的测试 🧪') },

  { name: 'with neither words nor files, to newer words', words: NEWER, files: 1, send: sent('') },
  {
    name: 'with neither words nor files, to words that came back',
    words: behind(FIRST, NEWER),
    returned: FIRST,
    files: 1,
    send: sent(''),
  },

  { name: 'behind the one before it', words: FIRST, returned: FIRST, files: 1, send: sent(SECOND, 1) },
  {
    name: 'behind the one before it, in front of newer words',
    words: behind(FIRST, NEWER),
    returned: FIRST,
    files: 1,
    send: sent(SECOND, 1),
  },
  {
    name: 'behind two before it, in front of newer words',
    words: behind(FIRST, SECOND, NEWER),
    returned: behind(FIRST, SECOND),
    files: 0,
    send: sent(THIRD),
  },
  {
    name: 'with files alone, behind the one before it and in front of newer words',
    words: behind(FIRST, NEWER),
    returned: FIRST,
    files: 1,
    send: sent('', 1),
  },
  {
    name: 'behind the one before it, with an empty line and blanks after that',
    words: `${FIRST}\n\n  `,
    returned: FIRST,
    files: 0,
    send: sent(SECOND),
  },
  {
    name: 'in front of newer words that begin with a line of their own',
    words: `${FIRST}\n\n\n  ${NEWER}`,
    returned: FIRST,
    files: 0,
    send: sent(SECOND),
  },

  {
    name: 'in front of the one before it, which has been changed',
    words: `${FIRST}, please`,
    returned: FIRST,
    files: 1,
    send: sent(SECOND, 1),
  },
  {
    name: 'in front of the one before it, written on in the next line',
    words: `${FIRST}\n${NEWER}`,
    returned: FIRST,
    files: 0,
    send: sent(SECOND),
  },
  {
    name: 'in front of the first of two before it, the second of which was taken out',
    words: behind(FIRST, NEWER),
    returned: behind(FIRST, SECOND),
    files: 0,
    send: sent(THIRD),
  },
  {
    name: 'in front of newer words, the one before it having been taken out',
    words: NEWER,
    returned: FIRST,
    files: 0,
    send: sent(SECOND),
  },
  { name: 'to a field the one before it was taken out of', words: '', returned: FIRST, files: 0, send: sent(SECOND) },

  { name: 'with as many files as there is room for', words: NEWER, files: 5, send: sent(FIRST, 3) },
  { name: 'with more files than there is room for', words: NEWER, files: 5, send: sent(FIRST, 5) },
  {
    name: 'behind the one before it, with more files than there is room for',
    words: FIRST,
    returned: FIRST,
    files: 5,
    send: sent(SECOND, 5),
  },
  { name: 'with files alone, and no room for any', words: NEWER, files: MAX_ATTACHMENTS, send: sent('', 1) },

  { name: 'as a command, behind newer words', words: NEWER, files: 0, send: command },
  {
    name: 'as a command, behind newer words that stand behind the one before it',
    words: behind(FIRST, NEWER),
    returned: FIRST,
    files: 1,
    send: command,
  },
  {
    name: 'as a command, behind the one before it, which has been changed',
    words: `${FIRST}, please`,
    returned: FIRST,
    files: 0,
    send: command,
  },
  { name: 'as a command, to an empty field', words: '', files: 0, send: command },
  { name: 'as a command, to a field of blanks alone', words: ' \n  ', files: 0, send: command },
  { name: 'as a command, behind the one before it and nothing newer', words: FIRST, returned: FIRST, files: 0, send: command },
  {
    name: 'as a command, behind the one before it with an empty line and blanks after that',
    words: `${FIRST}\n\n  `,
    returned: FIRST,
    files: 0,
    send: command,
  },
  {
    name: 'in front of newer words that a command came back behind',
    words: behind(NEWER, COMMAND),
    files: 0,
    send: sent(FIRST),
  },
  {
    name: 'between the one before it and newer words that a command came back behind',
    words: behind(FIRST, NEWER, COMMAND),
    returned: FIRST,
    files: 0,
    send: sent(SECOND),
  },

  { name: 'in front of a command that came back', words: COMMAND, returned: COMMAND, files: 0, send: sent(FIRST, 1) },
  {
    name: 'in front of a command that came back and newer words behind that',
    words: behind(COMMAND, NEWER),
    returned: COMMAND,
    files: 0,
    send: sent(FIRST),
  },
  {
    name: 'in front of a command that came back, with an empty line and blanks after that',
    words: `${COMMAND}\n\n  `,
    returned: COMMAND,
    files: 0,
    send: sent(FIRST),
  },
  {
    name: 'in front of a command that came back and has been changed',
    words: `${COMMAND} and the tests`,
    returned: COMMAND,
    files: 0,
    send: sent(FIRST),
  },
  {
    name: 'behind a command and the message that came back in front of it',
    words: behind(FIRST, COMMAND),
    returned: behind(FIRST, COMMAND),
    files: 0,
    send: sent(SECOND),
  },
  {
    name: 'with files alone, to a command that came back',
    words: COMMAND,
    returned: COMMAND,
    files: 0,
    send: sent('', 1),
  },
  {
    name: 'as a command, behind a command that came back',
    words: COMMAND,
    returned: COMMAND,
    files: 0,
    send: { words: '/review', files: 0, command: true },
  },
  {
    name: 'as a command, behind newer words that stand behind a command that came back',
    words: behind(COMMAND, NEWER),
    returned: COMMAND,
    files: 0,
    send: { words: '/review', files: 0, command: true },
  },
];

/** As many files, no two of them the same. */
const files = (of: string, count: number): AttachmentDraft[] =>
  Array.from({ length: count }, (_, i) => ({ name: `${of}-${i}.log`, mime: 'text/plain', size: 1, data_base64: 'eA==' }));

export function comesBack({ words, returned, files: there, send }: Question): object {
  const held: Held = {
    text: words,
    attachments: files('there', there),
    returned: returned ?? null,
    returnedCommand: null,
    returnedFiles: [],
  };
  const back: Sent = { text: send.words, attachments: files('sent', send.files), command: send.command };
  const then = refill(held, back);
  return {
    then: {
      words: then.text,
      returned: then.returned ?? undefined,
      files: then.attachments.length,
      too_many: bringsTooMany(held, back) || undefined,
    },
  };
}
