import type { ButtonHTMLAttributes, ReactNode, Ref } from 'react';
import { cx } from '../lib/cx';

type Variant = 'default' | 'primary' | 'danger' | 'ghost';

/** What each is made of: dark glass for the one thing to press next, red where it cannot be taken back. */
const LOOK: Record<Variant, string | false> = {
  default: false,
  primary: 'ink-glass',
  danger: 'danger-glass',
  ghost: 'ghost',
};

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  small?: boolean;
  block?: boolean;
  busy?: boolean;
  /** The longest of its words where they change: it keeps room for them, so nothing beside it moves. */
  widest?: string;
  children?: ReactNode;
  /** The button element, for a caller that has to move focus to it. */
  ref?: Ref<HTMLButtonElement>;
}

export function Button({
  variant = 'default',
  small,
  block,
  busy,
  widest,
  className,
  children,
  disabled,
  type = 'button',
  ...rest
}: Props) {
  return (
    <button
      type={type}
      className={cx('btn', LOOK[variant], small && 'small', block && 'block', className)}
      disabled={disabled || busy}
      data-widest={widest}
      {...rest}
    >
      {busy ? <span className="spinner" aria-hidden /> : null}
      {children}
    </button>
  );
}
