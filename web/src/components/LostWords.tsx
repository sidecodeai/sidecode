import { useConnection } from '../stores/connection';
import { strings } from '../strings';

/**
 * That the connection is lost, in the one sentence there is for it. Its place is
 * there before there is anything to say, because a screen reader hears what
 * changes in a place it knows; so a page has one of these, and hears it once.
 */
export function LostWords({ className }: { className: string }) {
  const lost = useConnection((s) => s.lostSince !== null);
  return (
    <p className={className} aria-live="polite">
      {lost ? strings.connection.offline : null}
    </p>
  );
}
