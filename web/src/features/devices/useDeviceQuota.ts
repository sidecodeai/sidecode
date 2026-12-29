/**
 * A33 — the fresh half of a device page.
 *
 * `hello` and `agents.updated` carry an account without its windows, because
 * they come from files that change rarely. The windows are read on request, so
 * the page asks `device.agents` the moment it opens and keeps the reply here,
 * in the page's own state: nothing with limits in it reaches the devices store,
 * where the list and the new-session page would then diff against it every
 * quarter hour.
 *
 * The reply is held under the key of the request that fetched it — the device,
 * whether it was reachable, and which attempt this is — so a device change or a
 * Refresh reads as "Checking…" without the effect having to write that state.
 *
 * The app's own connection is not in the key. A reload or a link opens the page
 * before there is one, and the app itself refuses a request then, which says
 * nothing of the device, so the page waits for it. A lost connection leaves the
 * answer standing, and once it is back the page asks again.
 */
import { useCallback, useEffect, useState } from 'react';
import { errorText } from '../../lib/errors';
import { rpc } from '../../lib/gateway';
import { RequestError } from '../../lib/ws';
import type { AgentAccount } from '../../protocol/types';
import { useConnection } from '../../stores/connection';
import { useQuota } from '../../stores/quota';

/** Where the meters stand: waiting, drawn, or replaced by one line saying why. */
export type QuotaStatus = 'checking' | 'ready' | 'offline' | 'failed';

export interface DeviceQuota {
  status: QuotaStatus;
  /** Accounts with their limits, by agent id. Empty until the reply arrives. */
  accounts: Record<string, AgentAccount[]>;
  /** Why the request failed, when it did. */
  error: string | null;
  refresh: () => void;
}

interface Outcome {
  status: Exclude<QuotaStatus, 'checking'>;
  accounts: Record<string, AgentAccount[]>;
  error: string | null;
}

const checking: Omit<DeviceQuota, 'refresh'> = { status: 'checking', accounts: {}, error: null };

export function useDeviceQuota(deviceId: string | undefined, online: boolean): DeviceQuota {
  const connected = useConnection((s) => s.status === 'open');
  const [attempt, setAttempt] = useState(0);
  const [answered, setAnswered] = useState<{ key: string; outcome: Outcome } | null>(null);
  const key = `${deviceId ?? ''}:${online}:${attempt}`;

  useEffect(() => {
    // An offline device has accounts and no meters: asking could only time out.
    if (deviceId === undefined || !online || !connected) return;
    let cancelled = false;
    const requested = `${deviceId}:${online}:${attempt}`;
    void rpc('device.agents', { device_id: deviceId })
      .then((result) => {
        // A73: the windows outlive the page, for the rings beside the session list.
        useQuota.getState().keep(deviceId, result.agents);
        if (cancelled) return;
        const accounts: Record<string, AgentAccount[]> = {};
        for (const agent of result.agents) {
          if (agent.accounts) accounts[agent.agent] = agent.accounts;
        }
        setAnswered({ key: requested, outcome: { status: 'ready', accounts, error: null } });
      })
      .catch((err: unknown) => {
        // What ends with the connection is no refusal, and is asked again on the next one.
        if (cancelled || useConnection.getState().status !== 'open') return;
        const gone = err instanceof RequestError && err.code === 'device_offline';
        setAnswered({
          key: requested,
          outcome: gone
            ? { status: 'offline', accounts: {}, error: null }
            : { status: 'failed', accounts: {}, error: errorText(err) },
        });
      });
    return () => {
      cancelled = true;
    };
  }, [deviceId, online, connected, attempt]);

  const refresh = useCallback(() => setAttempt((n) => n + 1), []);
  if (!online) return { status: 'offline', accounts: {}, error: null, refresh };
  if (answered?.key !== key) return { ...checking, refresh };
  return { ...answered.outcome, refresh };
}
