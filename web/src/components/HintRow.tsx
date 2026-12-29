import { ChevronRight } from 'lucide-react';
import type { ReactNode } from 'react';
import { cx } from '../lib/cx';
import './hintRow.css';

export { phrase } from './phrase';

interface Props {
  icon: ReactNode;
  /** The words: plain text for what was done, `Obj` for what to, `Extra` for the rest. */
  children: ReactNode;
  /** The row opens and closes something under it, and has a chevron that says which. */
  onToggle?: () => void;
  expanded?: boolean;
  /** The row does something else when it is pressed. */
  onClick?: () => void;
  title?: string;
  className?: string;
}

/**
 * One quiet line: an icon and a few words in three greys. It is a button only
 * when there is something to press it for.
 */
export function HintRow({ icon, children, onToggle, expanded = false, onClick, title, className }: Props) {
  const press = onToggle ?? onClick;
  const content = (
    <>
      <span className="hint-icon" aria-hidden>
        {icon}
      </span>
      <span className="hint-words">{children}</span>
      {onToggle ? <ChevronRight className="hint-chevron" aria-hidden /> : null}
    </>
  );
  if (!press) {
    return (
      <div className={cx('hint-row', className)} title={title}>
        {content}
      </div>
    );
  }
  return (
    <button
      type="button"
      className={cx('hint-row', className)}
      title={title}
      aria-expanded={onToggle ? expanded : undefined}
      onClick={press}
    >
      {content}
    </button>
  );
}

/** What the line is about, a file or a command: the one part that is cut short when room runs out. */
export function Obj({ children, title }: { children: ReactNode; title?: string }) {
  return (
    <b className="hint-obj" title={title}>
      {children}
    </b>
  );
}

/** A count or a duration after the words, behind a dot of its own; `bad` is a failure among them. */
export function Extra({ children, bad = false }: { children: ReactNode; bad?: boolean }) {
  return (
    <span className="hint-extra">
      {' · '}
      {bad ? <span className="hint-bad">{children}</span> : children}
    </span>
  );
}
