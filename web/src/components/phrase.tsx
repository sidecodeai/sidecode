import { Fragment, type ReactNode } from 'react';

/**
 * A sentence of the string tables with its gaps filled: "Read {a} and {more}
 * more files" with a node for `a` and a number for `more`. Text and numbers
 * come back as one run of plain text, exactly as the template spaces them, and
 * a node keeps its place between two of them.
 */
export function phrase(template: string, parts: Record<string, ReactNode>): ReactNode[] {
  const out: ReactNode[] = [];
  let text = '';
  const flush = (): void => {
    if (text !== '') out.push(text);
    text = '';
  };
  // Every odd piece is the name of a gap.
  for (const [i, piece] of template.split(/\{(\w+)\}/).entries()) {
    const part = i % 2 === 0 ? piece : parts[piece];
    if (typeof part === 'string' || typeof part === 'number') {
      text += part;
    } else {
      flush();
      out.push(<Fragment key={piece}>{part}</Fragment>);
    }
  }
  flush();
  return out;
}
