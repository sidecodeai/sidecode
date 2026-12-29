/**
 * A turn the usage limit ended, which Simple tells in one row (`docs/DESIGN.md`
 * § "Paused by the usage limit"): what the agent said of it right before the
 * end of the turn and the times the device set right after it are the same news.
 */
import type { ErrorEvent, LimitStop, ResumeEvent, SessionEvent, TurnCompletedEvent } from '../../protocol/types';
import type { TimelineItem } from '../../stores/timeline';
import { limitStopText } from './resume';
import type { Row } from './timelineRows';

/** A block whose event is of one kind. */
type Of<E extends SessionEvent> = TimelineItem & { readonly event: E };

export interface LimitRow {
  readonly kind: 'limit';
  /** The first block's, so that the row keeps it as the others join. */
  readonly key: string;
  /** What the agent said of the limit, if it failed with it. */
  readonly errors: readonly Of<ErrorEvent>[];
  readonly end: Of<TurnCompletedEvent & { limit: LimitStop }>;
  /** The times the device set to go on at, of which the last one counts. */
  readonly resumes: readonly Of<ResumeEvent>[];
}

/** The blocks of the row, in order. */
export const stopParts = ({ errors, end, resumes }: LimitRow): TimelineItem[] => [...errors, end, ...resumes];

/** The sentence the row is drawn as, and is heard as. */
export const stopSentence = ({ end, resumes }: LimitRow): string =>
  limitStopText(end.event.limit, resumes.at(-1)?.event);

/** Whether what the block says decides which blocks share the row of a stop. */
export const isOfStop = ({ kind }: SessionEvent): boolean =>
  kind === 'error' || kind === 'turn_completed' || kind === 'resume';

/** Whether an error can be what the agent said of the limit: it does not name anything else. */
export const mayBeLimit = ({ code }: ErrorEvent): boolean => !code || code === 'rate_limit';

const isLimitEnd = (item: TimelineItem): item is LimitRow['end'] =>
  item.event.kind === 'turn_completed' && Boolean(item.event.limit);

/** The device set a time to go on at. That it gave one up is news of its own. */
const isTimeSet = (item: TimelineItem): item is Of<ResumeEvent> =>
  item.event.kind === 'resume' && (item.event.status === 'scheduled' || item.event.status === 'rescheduled');

/** The same rows, with all that is said of one stop at the limit in one. */
export function withLimitStops(rows: readonly Row[]): Row[] {
  const told: Row[] = [];
  for (const row of rows) {
    const item = row.kind === 'item' ? row.item : null;
    const before = told.at(-1);
    if (item && isLimitEnd(item)) {
      const errors = takeErrors(told);
      told.push({ kind: 'limit', key: (errors[0] ?? item).key, errors, end: item, resumes: [] });
    } else if (item && isTimeSet(item) && before?.kind === 'limit') {
      told[told.length - 1] = { ...before, resumes: [...before.resumes, item] };
    } else {
      told.push(row);
    }
  }
  return told;
}

/**
 * Takes the errors that are the limit's own off the end of the rows. No device
 * marks them with a `code`, but what a turn failed with is the last thing it
 * sends before the end; an error before that one is the limit's only if it says
 * the same.
 */
function takeErrors(rows: Row[]): Of<ErrorEvent>[] {
  const errors: Of<ErrorEvent>[] = [];
  for (;;) {
    const last = rows.at(-1);
    const item = last?.kind === 'item' ? last.item : null;
    if (!item || !isOwnError(item, errors[0])) return errors;
    errors.unshift(item);
    rows.pop();
  }
}

/** Whether the block is an error of the limit's, given the one right after it. */
function isOwnError(item: TimelineItem, next: Of<ErrorEvent> | undefined): item is Of<ErrorEvent> {
  const { event } = item;
  if (event.kind !== 'error' || !mayBeLimit(event)) return false;
  return event.code === 'rate_limit' || next === undefined || next.event.message === event.message;
}
