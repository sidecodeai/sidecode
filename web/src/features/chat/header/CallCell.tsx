import { useRef } from 'react';
import { useFocusReturn } from '../../../lib/useFocusReturn';
import { LiveButton } from '../../live/LiveButton';
import type { LiveEntryState } from '../../live/useLiveEntry';

interface Props {
  live: LiveEntryState;
  /** Puts focus on "…", the assistant's way in with no call on. */
  giveFocusBack: () => void;
}

/** The voice assistant's button while a call is on. The call can end by itself, with focus on it. */
export function CallCell({ live, giveFocusBack }: Props) {
  const button = useRef<HTMLButtonElement>(null);
  useFocusReturn(button, giveFocusBack);
  return <LiveButton ref={button} entry={live} onPress={live.open ? live.close : live.show} />;
}
