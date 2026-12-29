import type { ReactNode } from 'react';
import { Link } from 'react-router';
import { cx } from '../lib/cx';
import { useTooltip } from './useTooltip';
import './discButton.css';

interface Props {
  to: string;
  /** The link's accessible name, and what its tooltip says. */
  label: string;
  className?: string;
  /** The icon. */
  children: ReactNode;
}

/** `DiscButton` for a control that goes somewhere: a link, on the same disc of glass. */
export function DiscLink({ to, label, className, children }: Props) {
  const { triggerProps, tooltip } = useTooltip(label, 'bottom');
  return (
    <>
      <Link
        to={to}
        {...triggerProps}
        className={cx('icon-btn disc-btn glass', className)}
        aria-label={label}
      >
        {children}
      </Link>
      {tooltip}
    </>
  );
}
