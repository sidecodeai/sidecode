import { ArrowDown } from 'lucide-react';
import { strings } from '../../strings';

/**
 * The way back down, a disc of glass centred over the dock. It is on screen
 * whenever the reader is away from the tail and not on the way there — paging up
 * through history needs a way back too — and widens into a capsule carrying what
 * arrived while they were away. It gives way while a pending request's controls
 * are on screen, so it never covers what the reader is asked to answer. The words
 * live in the accessible name, as on the phone.
 */
export function BackToLatest({ missed, onClick }: { missed: number; onClick: () => void }) {
  const count = missed > 0 ? strings.chat.newUpdates(missed) : null;
  return (
    <div className="back-to-latest-disc glass">
      <button
        type="button"
        className={count ? 'back-to-latest counted' : 'back-to-latest'}
        title={strings.chat.backToLatest}
        aria-label={count ? strings.chat.backToLatestCount(count) : strings.chat.backToLatest}
        onClick={onClick}
      >
        <ArrowDown size={18} strokeWidth={1.7} aria-hidden />
        {count ? <span>{count}</span> : null}
      </button>
    </div>
  );
}
