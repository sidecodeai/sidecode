import { cx } from '../lib/cx';
import { TooltipButton, type TooltipButtonProps } from './TooltipButton';
import './discButton.css';

/** An icon on a 40 px disc of glass: a control that floats over the page. */
export function DiscButton({ className, ...rest }: TooltipButtonProps) {
  return <TooltipButton {...rest} className={cx('disc-btn glass', className)} />;
}
