import { useState } from 'react';
import { saysNoConnection, saysOffline } from '../../lib/errors';
import { useConnection } from '../../stores/connection';

/**
 * Which failures a page has said long enough, because they are over: that there is no connection,
 * while there is one, and that the computer is offline, at the moment it is back. Every other one
 * waits to be read.
 *
 * That the computer is online is not enough. One that has just gone is still online in the list when
 * it refuses something, and a refusal that comes after it is back says that what was asked for failed
 * all the same.
 */
export function useIsOver(online: boolean): (failure: string) => boolean {
  const connected = useConnection((s) => s.status === 'open');
  const [wasOnline, setWasOnline] = useState(online);
  if (wasOnline !== online) setWasOnline(online);
  const back = online && !wasOnline;
  return (failure) => (connected && saysNoConnection(failure)) || (back && saysOffline(failure));
}
