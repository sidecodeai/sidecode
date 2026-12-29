/** Colours and other orders to a terminal, which a log can be full of. */
// eslint-disable-next-line no-control-regex
const TERMINAL_ORDERS = /\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))/g;

/** Longer than this it is slow to lay out as Markdown, and is shown as it was written. */
const MARKDOWN_LETTERS = 200_000;

/** A text as it is read: its last character may be half of one, where the text goes on. */
export function textIn(bytes: Uint8Array): string {
  return new TextDecoder().decode(bytes, { stream: true }).replace(TERMINAL_ORDERS, '').replace(/\r\n?/g, '\n');
}

export const readsAsMarkdown = (path: string, text: string): boolean =>
  /\.(?:md|mdx|markdown)$/i.test(path) && text.length <= MARKDOWN_LETTERS;

/** Some lines of a text, laid out together once they come near the screen. */
export interface TextPiece {
  /** Each of its lines with the line feed that ends it. */
  text: string;
  lines: number;
  /** The line the agent named. */
  isNamed: boolean;
}

const PIECE_LINES = 200;

/** The text in pieces, and the line that was named by itself. A text that is read on keeps all but its last. */
export function piecesOf(text: string, line: number | null): TextPiece[] {
  const lines = text.replace(/\n$/, '').split('\n');
  const pieces: TextPiece[] = [];
  const put = (from: number, to: number, isNamed: boolean) =>
    pieces.push({ text: `${lines.slice(from, to).join('\n')}\n`, lines: to - from, isNamed });
  const named = line !== null && line >= 1 && line <= lines.length ? line - 1 : null;
  for (let at = 0; at < lines.length; ) {
    const end = Math.min(lines.length, (Math.floor(at / PIECE_LINES) + 1) * PIECE_LINES);
    if (at === named) {
      put(at, at + 1, true);
      at += 1;
    } else {
      const to = named !== null && named > at ? Math.min(end, named) : end;
      put(at, to, false);
      at = to;
    }
  }
  return pieces;
}

/** The first line a name points at: ":42", ":42-50" and "#L42" all mean 42. */
export function lineOf(written: string): number | null {
  const number = /\d+/.exec(written)?.[0];
  return number === undefined ? null : Number(number);
}
