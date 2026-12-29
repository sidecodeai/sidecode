import { useCallback, useRef } from 'react';
import { useLocation } from 'react-router';
import { initialView } from './callState';
import { LiveButton } from './LiveButton';
import { LiveSurface } from './LiveSurface';
import { useLive } from './store';
import { liveStrings as t } from './strings';
import { useLiveEntry } from './useLiveEntry';

/**
 * A call that is on, on a page with no entry to the voice assistant: its button, in the corner
 * where the other pages have theirs, and all that the button opens or that comes up by itself.
 * `App` draws it beside its routes rather than any page drawing it, so it is there on every page
 * that does not say it has an entry (`usePageEntry`). Without a call there is no trace of it, and
 * the gateway is asked nothing.
 */
export function CallCorner() {
  const { pathname } = useLocation();
  const needed = useLive((s) => s.entries === 0 && s.view !== initialView);
  // The next page starts over with its panel closed, as pages with an entry of their own do.
  return needed ? <Corner key={pathname} /> : null;
}

function Corner() {
  const entry = useLiveEntry();
  const corner = useRef<HTMLElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const under = useCallback(() => corner.current, []);
  const giveFocusBack = useCallback(() => button.current?.focus({ preventScroll: true }), []);

  return (
    <>
      {entry.status !== null && entry.inCall ? (
        <aside className="call-corner glass" aria-label={t.title} ref={corner}>
          <LiveButton entry={entry} ref={button} onPress={entry.open ? entry.close : entry.show} />
        </aside>
      ) : null}
      <LiveSurface entry={entry} under={under} giveFocusBack={giveFocusBack} />
    </>
  );
}
