import type { ReactNode } from 'react';
import { CircleAlert, CircleStop, Clock, Info, TriangleAlert, type LucideIcon } from 'lucide-react';
import { cx } from '../../../lib/cx';
import { strings } from '../../../strings';
import { limitEndText, resumeRowText } from '../resume';
import type {
  ErrorEvent,
  NoticeEvent,
  ResumeEvent,
  TurnCompletedEvent,
} from '../../../protocol/types';

interface NoticeProps {
  icon: LucideIcon;
  tone?: 'warn' | 'error';
  /** An error is read out as soon as it is there. */
  alert?: boolean;
  children: ReactNode;
}

/** A word from the device or about the turn, in a step's measures but never cut short. */
function Notice({ icon: Icon, tone, alert = false, children }: NoticeProps) {
  return (
    <p className={cx('notice', tone)} role={alert ? 'alert' : undefined}>
      <Icon size={16} aria-hidden />
      <span>{children}</span>
    </p>
  );
}

const LEVELS: Record<NoticeEvent['level'], Pick<NoticeProps, 'icon' | 'tone'>> = {
  info: { icon: Info },
  warn: { icon: TriangleAlert, tone: 'warn' },
  error: { icon: CircleAlert, tone: 'error' },
};

export function NoticeRow({ event }: { event: NoticeEvent }) {
  return <Notice {...LEVELS[event.level]}>{event.text}</Notice>;
}

/** What went wrong, in the words it came in. */
export function ErrorLine({ event, alert }: { event: ErrorEvent; alert?: boolean }) {
  return (
    <Notice icon={CircleAlert} tone="error" alert={alert}>
      {event.message}
      {event.code ? <span className="notice-code mono"> {event.code}</span> : null}
    </Notice>
  );
}

export function TurnEndRow({ event }: { event: TurnCompletedEvent }) {
  // A35: a turn the vendor's usage limit ended is not a failure the reader can
  // act on, so it reads as a notice and says when the limit resets.
  if (event.limit) return <Notice icon={Clock}>{limitEndText(event.limit)}</Notice>;
  if (event.stop_reason === 'interrupted') {
    return <Notice icon={CircleStop}>{strings.chat.turnInterrupted}</Notice>;
  }
  return (
    <Notice icon={CircleAlert} tone="error">
      {strings.chat.turnFailed}
    </Notice>
  );
}

/**
 * A35 (5.15): what the device did about the resume, in the notice voice. The
 * `fired` step draws nothing — the prompt itself appears in the person's
 * bubble, captioned, and the turn it starts reads as a remote turn does.
 */
export function ResumeRow({ event }: { event: ResumeEvent }) {
  const text = resumeRowText(event);
  return text === null ? null : <Notice icon={Clock}>{text}</Notice>;
}
