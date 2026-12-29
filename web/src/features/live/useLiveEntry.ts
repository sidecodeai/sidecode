import { useCallback, useEffect, useState } from 'react';
import { useAuth } from '../../stores/auth';
import type { LiveStatus } from './api';
import { announcement, blockEnd } from './callState';
import { loadSaved } from './liveCall';
import { useLive } from './store';
import { useLiveCall, type LiveCall } from './useLiveCall';
import { useLiveStatus } from './useLiveStatus';

export interface LiveEntryState {
  /** What the gateway says of the assistant for this account; null where it does not offer it. */
  status: LiveStatus | null;
  /** Ask the gateway again, answering with what it says now. */
  refresh: () => Promise<LiveStatus>;
  call: LiveCall;
  /** A call is on, or being set up. */
  inCall: boolean;
  /** The panel is open, by hand or because it has something for the person. */
  open: boolean;
  /** It was opened by hand, so focus goes into it; one that comes up by itself leaves focus alone. */
  byHand: boolean;
  show: () => void;
  close: () => void;
}

/**
 * What an entry to the voice assistant goes by, however it is drawn (`LiveEntry`, the header of a
 * conversation, `CallCorner` for a page with neither). One is mounted at a time as the route
 * changes, and every one shows the same call.
 * An account that is offered the assistant but cannot have a call now is told why in the panel, in
 * place of Start. A draft the assistant is waiting on a yes for brings the panel up: the person
 * decides on what they can see. So does a call the account itself ended, once, with the gateway
 * asked how things stand.
 */
export function useLiveEntry(): LiveEntryState {
  const username = useAuth((s) => s.username) ?? '';
  // A page that comes up with a draft waiting for a yes shows it, whatever the page before did with it.
  const [shown, setShown] = useState<'by-hand' | 'by-itself' | null>(() =>
    useLive.getState().view.draft === null ? null : 'by-itself',
  );
  const open = shown !== null;
  const { status, refresh } = useLiveStatus(username, open);
  const enabled = status?.enabled === true;
  // What the panel was last brought up for, anywhere in the app: a new page starts from it.
  const [announced, setAnnounced] = useState(() => useLive.getState().announced);
  const call = useLiveCall();

  const waiting = announcement(call.view);
  const ended = blockEnd(call.view);
  if (waiting !== null && waiting !== announced) {
    // Shown once per draft or ended call: closing the panel on it does not bring it back, a new one does.
    setAnnounced(waiting);
    if (!open) setShown('by-itself');
  }
  useEffect(() => {
    if (waiting === null) return;
    const first = useLive.getState().announced !== waiting;
    useLive.getState().announce(waiting);
    // The first sight of a call the account itself ended: the gateway is asked how things stand,
    // so that the panel says why in place of Start.
    if (first && waiting === ended) void refresh();
  }, [waiting, ended, refresh]);

  useEffect(() => {
    if (enabled) loadSaved();
  }, [enabled, open, username]);

  const { phase } = call.view;
  return {
    status: enabled ? status : null,
    refresh,
    call,
    inCall: phase === 'live' || phase === 'connecting',
    open,
    byHand: shown === 'by-hand',
    show: useCallback(() => setShown('by-hand'), []),
    close: useCallback(() => setShown(null), []),
  };
}
