import { cx } from '../lib/cx';
import { AgentLogo } from './AgentLogo';
import './quotaRing.css';

interface Props {
  agent: string;
  /** What is left of each usage window, 0 to 1: the shortest outside, the longest inside. */
  arcs: { left: number }[];
  /** A reading that may be out of date: its device is offline, or the last try failed. */
  dimmed?: boolean;
}

/** The drawing's own units, which are px at its natural size. */
const SIZE = 30;
const OUTER_RADIUS = 13.7;
const BETWEEN_ARCS = 3.2;

/**
 * What an agent's account has left, around its mark. It is drawn for the eye:
 * whatever holds it says the numbers.
 */
export function QuotaRing({ agent, arcs, dimmed = false }: Props) {
  const drawn = arcs.slice(0, 2);
  return (
    <span className={cx('quota-ring', dimmed && 'dimmed')} data-arcs={drawn.length} aria-hidden>
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} focusable="false">
        {drawn.map((arc, i) => (
          <Arc key={i} radius={OUTER_RADIUS - i * BETWEEN_ARCS} left={arc.left} />
        ))}
      </svg>
      <AgentLogo agent={agent} />
    </span>
  );
}

function Arc({ radius, left }: { radius: number; left: number }) {
  // Whole percents, which are what the words beside it say.
  const percent = Math.round(Math.min(1, Math.max(0, left)) * 100);
  const around = 2 * Math.PI * radius;
  const circle = { cx: SIZE / 2, cy: SIZE / 2, r: radius };
  return (
    <>
      <circle {...circle} className="quota-track" />
      <circle
        {...circle}
        className="quota-left"
        data-level={level(percent)}
        strokeDasharray={`${(around * percent) / 100} ${around}`}
        transform={`rotate(-90 ${SIZE / 2} ${SIZE / 2})`}
      />
    </>
  );
}

function level(percent: number): 'plenty' | 'low' | 'last' {
  if (percent <= 5) return 'last';
  return percent <= 20 ? 'low' : 'plenty';
}
