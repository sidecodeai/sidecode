/**
 * A71: what the gateway makes of the request an app sent the browser with,
 * asked under the signed-in account. The navigation that arrives from the
 * app's site carries no session cookie (SameSite=Strict), but this page's own
 * requests do, so whether anyone is signed in is the gateway's 401 here and
 * not how the page was opened; a 401 signs the tab out, and the login card
 * comes back with the same query.
 */
import { useCallback, useEffect, useState } from 'react';
import { ApiError, api, isUnauthorized, type ConnectClient, type ConnectRequestAnswer } from '../../lib/api';
import { useAuth } from '../../stores/auth';
import { leaveTo } from './leaveTo';

export type ConnectView =
  | { kind: 'loading' }
  /** A request the gateway will not trust the return address of, or no request at all. */
  | { kind: 'invalid' }
  /** The gateway could not be asked; Retry asks again. */
  | { kind: 'failed' }
  /** On the way back to the app. */
  | { kind: 'leaving' }
  | { kind: 'ready'; request: string; client: ConnectClient; account: string };

export function useConnectRequest(search: string) {
  const [view, setView] = useState<ConnectView>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const markSignedOut = useAuth((s) => s.markSignedOut);

  useEffect(() => {
    let live = true;
    api
      .connectRequest(search)
      .then((answer) => {
        if (live) setView(viewOf(answer));
      })
      .catch((err: unknown) => {
        if (!live) return;
        if (isUnauthorized(err)) markSignedOut();
        else setView({ kind: refused(err) ? 'invalid' : 'failed' });
      });
    return () => {
      live = false;
    };
  }, [search, attempt, markSignedOut]);

  const retry = useCallback(() => {
    setView({ kind: 'loading' });
    setAttempt((n) => n + 1);
  }, []);

  return { view, setView, retry };
}

/** A refusal the person cannot fix here: 400, or 404 from a gateway without the connector. */
export const refused = (err: unknown): boolean =>
  err instanceof ApiError && (err.status === 400 || err.status === 404);

/** A refusal the gateway sends back to the app leaves at once; a request is asked about. */
function viewOf(answer: ConnectRequestAnswer): ConnectView {
  if ('redirect' in answer && typeof answer.redirect === 'string') {
    return leaveTo(answer.redirect) ? { kind: 'leaving' } : { kind: 'invalid' };
  }
  if ('request' in answer && typeof answer.request === 'string' && answer.client) {
    return { kind: 'ready', request: answer.request, client: answer.client, account: answer.account };
  }
  return { kind: 'invalid' };
}
