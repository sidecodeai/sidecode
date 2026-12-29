import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { cx } from '../../lib/cx';
import './composerNote.css';

interface Props {
  /** `bad` for what went wrong; anything else is said in the quiet grey. */
  tone?: 'quiet' | 'bad';
  role?: 'alert' | 'status' | 'note';
  icon?: ReactNode;
  /** What can be done about it, at the line's end: `NoteButton`s. */
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** One line in the composer's glass, over the field, in the one small type they all share. */
export function ComposerNote({ tone = 'quiet', role, icon, actions, className, children }: Props) {
  return (
    <div className={cx('composer-note', className)} data-tone={tone} role={role}>
      {icon ? (
        <span className="composer-note-icon" aria-hidden>
          {icon}
        </span>
      ) : null}
      <div className="composer-note-words">{children}</div>
      {actions}
    </div>
  );
}

export function NoteButton(props: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...props} className="composer-note-btn" />;
}
