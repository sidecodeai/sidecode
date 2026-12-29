import type { AnimationEvent, ReactNode } from 'react';
import { cx } from '../lib/cx';
import { useConnection } from '../stores/connection';
import type { Ring } from './sessionRing';
import './agentDisc.css';

export interface MarkDiscProps {
  ring?: Ring;
  /** The row of a list, the title of a page or a line of text: 44, 32 or 22 px, and more with larger text. */
  size?: 'row' | 'title' | 'line';
  /** No disc behind the mark, which already stands on glass or on the canvas. */
  plain?: boolean;
  /** What it stands for is on a device that is offline. */
  faded?: boolean;
  /** What a screen reader hears. Without it the disc is decoration, and the words beside it say it all. */
  label?: string;
  className?: string;
}

/**
 * Sets a ring that begins to turn by the page's clock instead of the moment it
 * began, so that all of them step in the same frames (`agentDisc.css`). It
 * begins again whenever it is drawn again, as in a sidebar that comes back.
 */
function keepTime({ currentTarget: ring }: AnimationEvent<HTMLSpanElement>): void {
  for (const turn of ring.getAnimations()) turn.startTime = 0;
}

/**
 * A mark on a small disc of glass, and around it a ring that says how what it
 * stands for is doing. The ring of one at work stands still while the connection
 * is lost: nobody knows then whether it goes on.
 */
export function MarkDisc({
  ring = 'none',
  size = 'row',
  plain = false,
  faded = false,
  label,
  className,
  children,
}: MarkDiscProps & { children: ReactNode }) {
  const lost = useConnection((s) => s.lostSince !== null);
  return (
    <span
      className={cx('agent-disc', className)}
      data-size={size}
      data-ring={ring}
      data-still={lost || undefined}
      data-faded={faded || undefined}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      {plain ? null : <span className="agent-disc-body glass-flat" />}
      {children}
      {ring === 'none' ? null : <span className="agent-disc-ring" onAnimationStart={keepTime} />}
    </span>
  );
}
