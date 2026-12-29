import { useLayoutEffect, useMemo, useRef } from 'react';
import { piecesOf } from './shownText';

/** The height of a line that is not wrapped (`.file-text`). */
const LINE = 21;
/** So many pieces from the named line are laid out at once, so that nothing moves it once it is in sight. */
const NEAR = 2;

/** A text as it was written, from the line that was named with it. */
export function SourceText({ text, line }: { text: string; line: number | null }) {
  const pieces = useMemo(() => piecesOf(text, line), [text, line]);
  const mark = useRef<HTMLElement>(null);
  const named = pieces.findIndex((piece) => piece.isNamed);

  useLayoutEffect(() => {
    if (named >= 0) mark.current?.scrollIntoView({ block: 'center' });
  }, [named]);

  return (
    <pre className="file-text squircle">
      {pieces.map((piece, at) => {
        if (piece.isNamed) {
          return (
            <mark key={at} ref={mark}>
              {piece.text}
            </mark>
          );
        }
        const isFar = named < 0 || Math.abs(at - named) > NEAR;
        return (
          <span
            key={at}
            data-far={isFar || undefined}
            style={isFar ? { containIntrinsicBlockSize: `auto ${piece.lines * LINE}px` } : undefined}
          >
            {piece.text}
          </span>
        );
      })}
    </pre>
  );
}
