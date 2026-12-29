import { useId, type ReactNode } from 'react';
import { cx } from '../../../lib/cx';
import { strings } from '../../../strings';
import { useShownWhole } from '../openedSteps';
import '../codeCard.css';

/** A card this long is drawn whole; a longer one is held at its first lines. */
const HELD_LINES = 14;

interface Props {
  /** What the card is, a file or a language, and at its end what can be done with it. */
  head?: ReactNode;
  aside?: ReactNode;
  /** How many lines there are to show. With none the heading is all there is. */
  lines: number;
  /** The lines, or what draws as many of them as show: a patch can have thousands. */
  children: ReactNode | ((count: number) => ReactNode);
  /** Remembers under this name whether the card is shown to its end (`openedSteps.ts`). */
  name?: string;
  /** A screen reader says the heading on the way into the card, which is one of several. */
  group?: boolean;
  className?: string;
}

/**
 * Code in one card: a quiet heading over the lines. A long one is held at its
 * first lines, which fade out at the bottom, until the reader asks for the rest.
 */
export function CodeCard({ head, aside, lines, children, name, group = false, className }: Props) {
  const [whole, toggle] = useShownWhole(name);
  const headId = useId();
  const long = lines > HELD_LINES;
  const held = long && !whole;
  return (
    <div
      className={cx('code-card squircle', held && 'held', className)}
      role={group ? 'group' : undefined}
      aria-labelledby={group ? headId : undefined}
    >
      {head || aside ? (
        <div className="code-card-head" id={group ? headId : undefined}>
          {head}
          {aside ? <span className="code-card-aside">{aside}</span> : null}
        </div>
      ) : null}
      {lines > 0 ? (
        <pre className="scroll-thin">
          {typeof children === 'function' ? children(held ? HELD_LINES + 1 : lines) : children}
        </pre>
      ) : null}
      {long ? (
        <button type="button" className="code-card-more" aria-expanded={whole} onClick={toggle}>
          {whole ? strings.common.showLess : strings.steps.openAll}
        </button>
      ) : null}
    </div>
  );
}
