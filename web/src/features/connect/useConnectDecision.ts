/**
 * A71: Allow or Cancel. Either way the gateway answers with the address to
 * send the browser back to — with a code, or with `access_denied` — and the
 * page leaves for it. A ticket the gateway no longer honours (expired, or
 * another account's) makes the request not valid; a 401 signs the tab out; any
 * other failure is said under the buttons, which come back.
 */
import { useState } from 'react';
import { api, isUnauthorized } from '../../lib/api';
import { strings } from '../../strings';
import { useAuth } from '../../stores/auth';
import { leaveTo } from './leaveTo';
import { refused } from './useConnectRequest';

export type Decision = 'allow' | 'cancel';

interface Outcomes {
  onLeaving: () => void;
  onInvalid: () => void;
}

export function useConnectDecision(request: string, { onLeaving, onInvalid }: Outcomes) {
  const [deciding, setDeciding] = useState<Decision | null>(null);
  const [error, setError] = useState<string | null>(null);
  const markSignedOut = useAuth((s) => s.markSignedOut);

  async function decide(decision: Decision) {
    if (deciding !== null) return;
    setDeciding(decision);
    setError(null);
    try {
      const { redirect } = await api.connectDecision(request, decision === 'allow');
      if (leaveTo(redirect)) onLeaving();
      else onInvalid();
    } catch (err) {
      if (isUnauthorized(err)) markSignedOut();
      else if (refused(err)) onInvalid();
      else {
        setError(strings.errors.generic);
        setDeciding(null);
      }
    }
  }

  return { deciding, error, decide };
}
