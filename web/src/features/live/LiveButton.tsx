import type { Ref } from 'react';
import { AudioLines, MicOff } from 'lucide-react';
import { liveStrings as t } from './strings';
import type { LiveEntryState } from './useLiveEntry';
import './live.css';

interface Props {
  entry: LiveEntryState;
  onPress: () => void;
  ref?: Ref<HTMLButtonElement>;
}

/**
 * The button of an entry to the voice assistant. While a call is on it says so, with the panel
 * closed too, and its dot says who is speaking.
 */
export function LiveButton({ entry, onPress, ref }: Props) {
  const { speaker, muted } = entry.call.view;
  const quiet = entry.inCall && muted;
  const label = quiet ? t.openInCallMuted : entry.inCall ? t.openInCall : t.open;
  return (
    <button
      type="button"
      ref={ref}
      className="live-entry"
      data-active={entry.inCall}
      data-muted={quiet}
      aria-label={label}
      aria-expanded={entry.open}
      title={label}
      onClick={onPress}
    >
      {quiet ? <MicOff size={16} /> : <AudioLines size={16} />}
      {entry.inCall ? <span className="live-dot" data-speaker={speaker} aria-hidden /> : null}
    </button>
  );
}
