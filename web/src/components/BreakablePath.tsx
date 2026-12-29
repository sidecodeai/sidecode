import type { ReactNode } from 'react';

interface Props {
  path: string;
  /** Draws a name of it, where that is more than its letters. */
  draw?: (name: string) => ReactNode;
}

/** Behind every name but the last: a "/", or on Windows a "\". */
const NAME_ENDS = /(?<=[\\/])/;

/**
 * A whole path on as many lines as it takes. A line ends between two names, and inside one only where
 * that name alone is longer than the line: in a box of its own, a "-" in it ends none. A screen
 * reader finds the text alone, and none of the boxes.
 */
export function BreakablePath({ path, draw = asWritten }: Props) {
  return path.split(NAME_ENDS).map((name, index) => (
    <span key={index} role="none" className="path-part">
      {draw(name)}
    </span>
  ));
}

const asWritten = (name: string): string => name;
