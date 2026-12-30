import { useEffect, type UIEvent } from 'react';
import { cx } from '../../lib/cx';
import { baseName, relativeAgo } from '../../lib/format';
import { useNow } from '../../lib/useNow';
import type { PastSession } from '../../protocol/types';
import { strings } from '../../strings';
import type { PastList } from './usePastSessions';
import './commandMenu.css';
import './pastSessions.css';

/** The end is as good as in sight when less than a third of what is shown is still behind it. */
const isNearEnd = ({ scrollHeight, scrollTop, clientHeight }: HTMLElement): boolean =>
  scrollHeight - scrollTop - clientHeight < clientHeight / 3;

/**
 * A81 — the agent's sessions on this computer behind `/resume`, in the place, the glass and the width of the
 * command list. As there, the field keeps the focus and tells a screen reader of the row the keys are on.
 */
export function PastSessionList({ past }: { past: PastList }) {
  const { rows, highlight, optionId, opening } = past;
  const now = useNow(60_000);
  useEffect(() => {
    document.getElementById(optionId(highlight))?.scrollIntoView({ block: 'nearest' });
  }, [highlight, optionId]);

  const row = (session: PastSession, index: number) => (
    <li
      key={session.session_id}
      id={optionId(index)}
      role="option"
      aria-selected={index === highlight}
      aria-busy={session.session_id === opening}
      className={cx('command-row', 'past-row', index === highlight && 'active')}
      // The field must not lose focus to the click that opens a row.
      onMouseDown={(e) => e.preventDefault()}
      onMouseEnter={() => past.onHighlight(index)}
      onClick={() => past.open(session)}
    >
      <span className="past-words">
        <span className="past-title">{session.title.trim() || strings.sessions.untitled}</span>{' '}
        <span className="past-place">
          {baseName(session.cwd)} · {relativeAgo(session.updated_at, now)}
        </span>
      </span>
      {session.session_id === opening ? <span className="spinner" aria-hidden /> : null}
    </li>
  );

  return (
    <div className="command-menu popover-panel">
      <div
        className="past-list"
        onScroll={(e: UIEvent<HTMLDivElement>) => {
          if (isNearEnd(e.currentTarget)) past.loadMore();
        }}
      >
        {rows.length === 0 ? null : (
          <ul role="listbox" id={past.listId} aria-label={strings.compose.pastSessions}>
            {rows.map(row)}
          </ul>
        )}
        <PastNote past={past} />
      </div>
    </div>
  );
}

/** Behind the rows, or in their place: that more are being read, that they could not be, or that there are none. */
function PastNote({ past: { rows, state, words, retry } }: { past: PastList }) {
  if (state === 'ready') {
    if (rows.length > 0) return null;
    return (
      <p className="past-note" role="status">
        {words ? strings.compose.noPastMatch : strings.compose.noPastSessions}
      </p>
    );
  }
  if (state === 'failed') {
    return (
      <div className="past-note" role="status">
        <span>{strings.compose.pastFailed}</span>
        <button type="button" className="btn small" onMouseDown={(e) => e.preventDefault()} onClick={retry}>
          {strings.files.again}
        </button>
      </div>
    );
  }
  return (
    <p className="past-note" role="status">
      <span className="spinner" aria-hidden />
      <span className="sr-only">{strings.common.loading}</span>
    </p>
  );
}
