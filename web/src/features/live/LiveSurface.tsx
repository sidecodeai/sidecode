import { LivePanel } from './LivePanel';
import type { LiveEntryState } from './useLiveEntry';

interface Props {
  entry: LiveEntryState;
  /** What the panel hangs under: the bar or the capsule the entry is in. */
  under: () => Element | null;
  /** Puts focus on the button the panel came from. */
  giveFocusBack: () => void;
}

/** What an entry to the voice assistant opens. */
export function LiveSurface({ entry, under, giveFocusBack }: Props) {
  if (entry.status === null || !entry.open) return null;
  return (
    <LivePanel
      call={entry.call}
      status={entry.status}
      refresh={entry.refresh}
      under={under}
      takesFocus={entry.byHand}
      giveFocusBack={giveFocusBack}
      onClose={entry.close}
    />
  );
}
