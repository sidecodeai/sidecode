import { useCallback, useRef } from 'react';
import { LiveButton } from './LiveButton';
import { LiveSurface } from './LiveSurface';
import { useLiveEntry } from './useLiveEntry';
import { usePageEntry } from './usePageEntry';

/**
 * The voice assistant's entry in the top bar and in the terminal page's header: a button, and the
 * panel it opens under that bar. It renders nothing unless the gateway answers `/api/live/status`
 * and offers the assistant to the account, so a gateway without the feature shows no trace of it.
 */
export function LiveEntry() {
  const entry = useLiveEntry();
  const button = useRef<HTMLButtonElement>(null);
  const bar = useCallback(() => button.current?.closest('header') ?? button.current, []);
  const giveFocusBack = useCallback(() => button.current?.focus({ preventScroll: true }), []);
  usePageEntry(entry.status !== null);

  if (entry.status === null) return null;
  return (
    <>
      <LiveButton entry={entry} ref={button} onPress={entry.open ? entry.close : entry.show} />
      <LiveSurface entry={entry} under={bar} giveFocusBack={giveFocusBack} />
    </>
  );
}
