import type { ReactNode } from 'react';
import { CircleAlert, Clock } from 'lucide-react';
import { cx } from '../../lib/cx';

interface Props {
  /**
   * A pause, which is news; something that failed, which is read out at once; or
   * the connection being made again, which the page itself reads out (`LostWords`).
   */
  tone: 'pause' | 'failure' | 'reconnecting';
  /** The sentence. */
  children: ReactNode;
  /** What can be done about it: `.dock-btn` buttons. */
  actions?: ReactNode;
  className?: string;
}

const MARKS = {
  pause: <Clock size={16} aria-hidden />,
  failure: <CircleAlert size={16} aria-hidden />,
  reconnecting: <span className="spinner" />,
};

const HEARD = {
  pause: { role: 'status' },
  failure: { role: 'alert' },
  reconnecting: { 'aria-hidden': true },
};

/**
 * One strip of glass over the composer, for what the page itself has to say
 * about the conversation. Every one is set alike: a mark in the colour of what
 * happened, the sentence, and what can be done about it at its end.
 */
export function DockNotice({ tone, children, actions, className }: Props) {
  return (
    <div className={cx('dock-notice glass', tone, className)} {...HEARD[tone]}>
      <div className="dock-notice-words">
        {MARKS[tone]}
        <span>{children}</span>
      </div>
      {actions ? <div className="dock-notice-actions">{actions}</div> : null}
    </div>
  );
}
