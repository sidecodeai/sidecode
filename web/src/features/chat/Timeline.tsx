import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { strings } from '../../strings';
import { useAuth } from '../../stores/auth';
import { useSettings } from '../../stores/settings';
import type { TimelineState } from '../../stores/timeline';
import { BackToLatest } from './BackToLatest';
import { HistoryNotice } from './HistoryNotice';
import { LimitWords } from './LimitWords';
import { createOpened, OpenedContext } from './openedSteps';
import { PendingControlContext, showsBackToLatest, usePendingControls } from './pendingControls';
import { endsWithRequest, RequestAtEndContext } from './requestAtEnd';
import type { TimelineHandlers } from './timelineHandlers';
import { RowList } from './RowList';
import { TurnContext } from './turnContext';
import { useMissedRows } from './useMissedRows';
import { useOlderSearch, useOpening } from './useOpening';
import { useReadingTracker } from './useReadingTracker';
import { useComputerOnline, useFoldedRows, useRows } from './useRows';
import { useScrollFollow } from './useScrollFollow';
import './timeline.css';

interface Props extends Omit<TimelineHandlers, 'sessionKey'> {
  timeline: TimelineState;
  historyLoading: boolean;
  historyHasMore: boolean;
  /** Whether the newest page was read: before that, empty means unknown, not "no messages". */
  historyLoaded: boolean;
  /** Whether a repair is asking the device for what was missed: empty is not known either. */
  repairing: boolean;
  /** Why the conversation could not be read, or null. */
  error: string | null;
  onRetry: () => void;
  onLoadOlder: () => void;
  footer?: ReactNode;
  /**
   * The conversation, as `<device>/<session>`, under which its reading
   * position is kept (`docs/DESIGN.md` § "Reading position"). The page keys
   * the timeline by it as well, so the follow state, the scroll and the
   * opening start again with every conversation.
   */
  sessionKey: string;
  /** Whether the rows are this open's, which is when the opening is placed. */
  current: boolean;
  /** How many pages of the rows were asked for, the newest included. */
  pagesAsked: number;
}

export function Timeline({
  timeline,
  historyLoading,
  historyHasMore,
  historyLoaded,
  repairing,
  error,
  footer,
  sessionKey,
  current,
  pagesAsked,
  onOpenFull,
  onApprove,
  onAnswer,
  onLoadOlder,
  onRetry,
}: Props) {
  const detail = useSettings((s) => s.timelineDetail);
  const account = useAuth((s) => s.username);
  const [opened] = useState(createOpened);
  const { rows, places, turn } = useRows(timeline, detail, sessionKey, opened);

  const onReachTop = useCallback(() => {
    if (historyHasMore && !historyLoading) onLoadOlder();
  }, [historyHasMore, historyLoading, onLoadOlder]);

  const { opening, looking } = useOpening({
    account,
    sessionKey,
    timeline,
    current,
    historyHasMore,
    pagesAsked,
  });

  // What there is to say over the rows, where there are any.
  const over =
    timeline.order.length === 0
      ? null
      : historyLoading
        ? strings.chat.loadingHistory
        : historyHasMore
          ? null
          : strings.chat.historyStart;

  const { ref, following, goingDown, settled, jumpToLatest, onScroll, readPlace } = useScrollFollow({
    // A pending send carries no `seq`, so count it into the revision as well.
    revision: `${timeline.lastSeq}.${timeline.optimistic.length}`,
    redraw: detail,
    firstKey: rows[0]?.key ?? null,
    over,
    onReachTop,
    opening,
  });
  // Whoever is on the way down to the latest is as good as there, but what they
  // missed stands until they are.
  const atLatest = following || goingDown;
  // Rows behind an "earlier steps" line are rows all the same.
  const missed = useMissedRows({ rows, places }, detail, following);
  useOlderSearch(looking && !settled, historyLoading, onLoadOlder);
  useReadingTracker(ref, account, sessionKey, timeline.lastSeq);
  const pending = usePendingControls(ref);
  const drawn = useFoldedRows(rows, detail, atLatest, opened);
  const { order, optimistic } = timeline;
  const online = useComputerOnline(sessionKey);
  // Nobody is asked to begin where something was said or the agent is at work,
  // nor while the computer is offline, which the line at the end says instead.
  // That there is nothing yet is known only once a read has succeeded and nothing
  // is being fetched: a pending or a failed read, or a repair under way, says nothing.
  const unbegun = online && order.length === 0 && optimistic.length === 0 && turn === null;
  const known = historyLoaded && !historyLoading && !repairing && error === null;

  // The parts a step's device left out come after the press that asked for them.
  // Whether the reader is still at the end is read again then too, or they would
  // be pulled down from what they opened.
  useEffect(() => opened.subscribe(() => requestAnimationFrame(readPlace)), [opened, readPlace]);

  // One object for as long as it can be: every row is drawn anew with another.
  const handlers = useMemo<TimelineHandlers>(
    () => ({ sessionKey, onOpenFull, onApprove, onAnswer }),
    [sessionKey, onOpenFull, onApprove, onAnswer],
  );

  return (
    <div className="timeline-wrap">
      <div className="timeline scroll-thin" ref={ref} onScroll={onScroll}>
        <div className="timeline-inner">
          {over === null ? null : <p className="timeline-note">{over}</p>}

          {unbegun && known ? <p className="timeline-empty">{strings.chat.emptyTimeline}</p> : null}

          {/* A pending card's controls report where they are, so the way back
              down never lies over one. */}
          <PendingControlContext value={pending.track}>
            <OpenedContext value={opened}>
              <TurnContext value={turn}>
                <RowList rows={drawn} handlers={handlers} />
              </TurnContext>
            </OpenedContext>
          </PendingControlContext>
          {error === null ? null : <HistoryNotice message={error} onRetry={onRetry} />}
          {/* It closes the rows. A failure that has none over it stands alone:
              the footer would only say again that the device is offline. */}
          {error !== null && rows.length === 0 ? null : (
            <RequestAtEndContext value={error === null && endsWithRequest(rows)}>{footer}</RequestAtEndContext>
          )}
        </div>
      </div>

      {/* Only Simple has the sentence; Detailed reads out the error itself. */}
      {current && detail === 'simple' ? <LimitWords rows={rows} held={timeline.lastSeq} /> : null}

      {showsBackToLatest(atLatest, pending.controlOnScreen) ? (
        <BackToLatest missed={missed} onClick={jumpToLatest} />
      ) : null}
    </div>
  );
}
