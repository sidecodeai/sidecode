/**
 * The command a person reads. Codex hands every command to a shell and asks
 * about the whole call, `/bin/zsh -lc 'npm run typecheck'`; what will run is
 * the part in quotes.
 */

/** A shell started for one command, as far as that command. */
const SHELL_CALL = /^(?:\/[\w./-]*\/)?(?:ba|z|da|k)?sh -l?c (?=\S)/;

/**
 * One piece of a shell word: in single quotes, in double quotes with nothing in
 * them a shell would fill in, after a backslash, or bare.
 */
const WORD_PIECE = /'([^']*)'|"((?:[^"\\$`]|\\[^])*)"|\\([^\n])|([\w@%+=:,./-]+)/y;

/** The same where the end was cut off: a quote may be open there, on the first half of an escape. */
const CUT_PIECE = /'([^']*)(?:'|$)|"((?:[^"\\$`]|\\[^])*)(?:"|\\?$)|\\([^\n])|([\w@%+=:,./-]+)/y;

/** The line a device puts after what it kept of a text (`PROTOCOL.md` 5.7). */
const CUT_LINE = /\n…\[truncated\]$/;

/** More words than one, the first with nothing before it that a shell would read otherwise. */
const WORDS = /^(?!["'\\$`])(?:[^\s"'\\]|\\[^]|"(?:[^"\\]|\\[^])*"|'[^']*')+\s/;

/** What a backslash escapes between double quotes; one at the end of a line joins the lines. */
const ESCAPED = /\\([$`"\\])|\\\n/g;

/**
 * The command inside a call of a shell, or the text itself when it is not
 * exactly that: anything a shell would change on the way is shown as it came.
 * One the device `cut` may have lost the quote it ends in.
 */
export function bareCommand(command: string, { cut = false } = {}): string {
  const given = givenToShell(command);
  if (given === null) return command;
  const inner = cut ? cutWord(given) : oneWord(given, WORD_PIECE);
  return inner === null || inner.trim() === '' ? command : inner;
}

/**
 * The same of a command that has run, which nobody has to decide on. It may be
 * cut, and it may have no quotes at all: of a session it only watches, the
 * device has each command as a list of words, and puts blanks between them. A
 * shell given that would run the first word alone, so a request to run it is
 * not read like this.
 */
export function commandThatRan(command: string): string {
  const given = givenToShell(command);
  return given !== null && WORDS.test(given) ? given : bareCommand(command, { cut: true });
}

/** A command that arrived as its words, written the way a shell would read them back. */
export function joinWords(words: readonly string[]): string {
  return words
    .map((word) => (/^[\w@%+=:,./-]+$/.test(word) ? word : `'${word.replaceAll("'", `'"'"'`)}'`))
    .join(' ');
}

/** What a shell is started with, as the call has it; null where the text calls none. */
function givenToShell(command: string): string | null {
  const call = SHELL_CALL.exec(command);
  return call && command.slice(call[0].length);
}

/** What is left of the one word, and under it the line that says it was cut. */
function cutWord(text: string): string | null {
  const line = CUT_LINE.exec(text)?.[0] ?? '';
  const word = oneWord(text.slice(0, text.length - line.length), CUT_PIECE);
  return word === null ? null : word + line;
}

/** The one word `text` spells in a shell's quoting, piece by piece; null when it is more, or less, than one. */
function oneWord(text: string, pieces: RegExp): string | null {
  const piece = new RegExp(pieces);
  let word = '';
  while (piece.lastIndex < text.length) {
    const found = piece.exec(text);
    if (!found) return null;
    const [, single, double, escaped, bare] = found;
    word += single ?? double?.replace(ESCAPED, '$1') ?? escaped ?? bare ?? '';
  }
  return word;
}
