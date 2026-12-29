/**
 * A request that waits for the person. An approval, a plan and a question are
 * all this one card of glass; once it is settled it closes into a line of the
 * conversation, and pressing the line opens everything that was asked.
 */
import { Check, CircleDot, CircleSlash2, ShieldCheck, SquareTerminal, X, type LucideIcon } from 'lucide-react';
import { useLayoutEffect, useRef, useState, type FocusEvent, type ReactNode } from 'react';
import { HintRow } from '../../../components/HintRow';
import { cx } from '../../../lib/cx';
import { endingWords, type Ending } from './ending';
import { useClosing } from './pressApart';
import '../cards.css';

const ICONS: Record<Ending, LucideIcon> = {
  allowed: Check,
  refused: X,
  // Neither of the two: that would say what nobody here knows.
  chosen: CircleDot,
  answeredByMe: Check,
  answered: Check,
  byTerminal: SquareTerminal,
  byPolicy: ShieldCheck,
  expired: CircleSlash2,
};

interface Props {
  /** What kind of request it is: the class the timeline knows it by. */
  className: string;
  /** How it ended, or null while it waits. */
  ending: Ending | null;
  /** What the closed line says behind how it ended. */
  about: ReactNode;
  /** The id of the words that name the request. */
  labelledBy: string;
  children: ReactNode;
}

export function RequestCard({ className, ending, about, labelledBy, children }: Props) {
  const [open, setOpen] = useState(false);
  const isSettled = ending !== null;
  useClosing(isSettled);
  const keepFocus = useKeptFocus(isSettled);
  return (
    <section className={cx(className, ending && 'resolved')} {...keepFocus}>
      {/* It is here before the line is, so a screen reader hears how the request ended. */}
      <div aria-live="polite">
        {ending ? (
          <SettledLine ending={ending} expanded={open} onToggle={() => setOpen((was) => !was)}>
            {about}
          </SettledLine>
        ) : null}
      </div>
      {ending === null || open ? (
        <div className="ask glass squircle" role="group" aria-labelledby={labelledBy}>
          {children}
        </div>
      ) : null}
    </section>
  );
}

/**
 * The button that was pressed is gone once the request is settled. Whoever got
 * there by keyboard goes on from the line it left, not from the top of the page.
 */
function useKeptFocus(settled: boolean) {
  const ref = useRef<HTMLElement>(null);
  const inside = useRef(false);
  useLayoutEffect(() => {
    if (!settled || !inside.current) return;
    ref.current?.querySelector('button')?.focus({ preventScroll: true });
  }, [settled]);
  return {
    ref,
    onFocus: () => {
      inside.current = true;
    },
    onBlur: (e: FocusEvent<HTMLElement>) => {
      inside.current = e.currentTarget.contains(e.relatedTarget);
    },
  };
}

function SettledLine({
  ending,
  expanded,
  onToggle,
  children,
}: {
  ending: Ending;
  expanded: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const Icon = ICONS[ending];
  return (
    <HintRow icon={<Icon />} expanded={expanded} onToggle={onToggle}>
      <span>{endingWords(ending)}</span>
      {children}
    </HintRow>
  );
}

/** The words that name a request: who asks for what, and under it what for. */
export function AskHead({ id, lead, title }: { id: string; lead?: ReactNode; title?: ReactNode }) {
  return (
    <header className="ask-head" id={id}>
      {lead ? <p className="ask-lead">{lead}</p> : null}
      {title ? <p className="ask-title">{title}</p> : null}
    </header>
  );
}
