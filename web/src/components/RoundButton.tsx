import type { ButtonHTMLAttributes } from 'react';
import { cx } from '../lib/cx';
import './roundButton.css';

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** Dark glass for what one would press next, a quiet fill for anything else. */
  tone: 'ink' | 'quiet';
  /** What pressing it does, or while it is busy what is being done. */
  label: string;
  /**
   * It was pressed and the answer is on its way. It takes no more presses, but
   * stays enabled: a disabled button would drop the focus of whoever pressed it.
   */
  busy?: boolean;
};

/** The 40 px button at the end of a composer. Its child is an icon, or `StopMark`. */
export function RoundButton({
  tone,
  label,
  busy = false,
  type = 'button',
  className,
  onClick,
  children,
  ...rest
}: Props) {
  return (
    <button
      aria-busy={busy || undefined}
      aria-disabled={busy || undefined}
      {...rest}
      type={busy ? 'button' : type}
      className={cx('round-btn', tone === 'ink' && 'ink-glass', className)}
      data-tone={tone}
      aria-label={label}
      onClick={busy ? undefined : onClick}
    >
      {busy ? <span className="spinner" aria-hidden /> : children}
    </button>
  );
}

/** The rounded square that stops a turn. */
export function StopMark() {
  return <span className="stop-mark" aria-hidden />;
}
