import type { ReactNode, Ref } from 'react';
import { cx } from '../lib/cx';
import './composerBox.css';

interface Props {
  /** Attachments and notices, inside the glass and over the field. Nothing takes no room. */
  above?: ReactNode;
  /** The attach button. */
  leading: ReactNode;
  field: ReactNode;
  /** The permission mode and the model. */
  options?: ReactNode;
  /** The microphone and the round button. */
  trailing: ReactNode;
  /** The field takes a row of its own over the controls. */
  expanded: boolean;
  className?: string;
  boxRef?: Ref<HTMLDivElement>;
}

/**
 * The glass a message is written on, and nothing but its looks. The parts stand
 * in the same order in both shapes and only the grid moves them, so a field
 * that grows past a line is still the same element: its caret, its selection
 * and an input method's half-typed word survive.
 */
export function ComposerBox({
  above,
  leading,
  field,
  options,
  trailing,
  expanded,
  className,
  boxRef,
}: Props) {
  return (
    <div className={cx('composer-box glass', className)} data-expanded={expanded || undefined} ref={boxRef}>
      {above ? <div className="composer-box-above">{above}</div> : null}
      <div className="composer-box-lead">{leading}</div>
      <div className="composer-box-field">{field}</div>
      {options ? <div className="composer-box-options">{options}</div> : null}
      <div className="composer-box-trail">{trailing}</div>
    </div>
  );
}
