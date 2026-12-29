/**
 * A71: the apps connected to the signed-in account through MCP, as
 * `GET /api/connected-apps` last answered. The app asks at sign-in and Settings
 * each time it opens; it has a Connected apps section unless the gateway
 * answered 404, which is `absent`. `unknown` is a gateway that has not answered
 * yet, and what sign-out puts back, so the next account in the tab never reads
 * this one's apps.
 */
import { useEffect } from 'react';
import { create } from 'zustand';
import type { ConnectedApp } from '../lib/api';
import { fetchConnectedApps } from '../features/connected-apps/connectedAppsApi';

export type ConnectedAppsStatus = 'unknown' | 'absent' | 'failed' | 'listed';

interface ConnectedAppsState {
  status: ConnectedAppsStatus;
  apps: ConnectedApp[];
  /** Whether a request is out, so a retry after a failure can show it is waiting. */
  loading: boolean;
  /** Ask the gateway again. What is on show stays while the answer is out. */
  load: () => Promise<void>;
  /** Take away an app the gateway has disconnected. */
  remove: (id: string) => void;
  reset: () => void;
}

/**
 * Bumped by sign-out and by every disconnect, so an answer to a request sent
 * before either can no longer overwrite what came after it.
 */
let epoch = 0;

export const useConnectedApps = create<ConnectedAppsState>((set, get) => ({
  status: 'unknown',
  apps: [],
  loading: false,

  load: async () => {
    const sent = epoch;
    set({ loading: true });
    const answer = await fetchConnectedApps();
    if (sent !== epoch) return;
    const apps = answer.status === 'listed' ? answer.apps : [];
    set({ status: answer.status, apps, loading: false });
  },

  remove: (id) => {
    epoch += 1;
    set({ apps: get().apps.filter((app) => app.id !== id), loading: false });
  },

  reset: () => {
    epoch += 1;
    set({ status: 'unknown', apps: [], loading: false });
  },
}));

/**
 * Ask once per sign-in, so that Settings opens with the sections this gateway
 * has and none of them goes away again; `account` is null signed out. Opened at
 * its own address Settings has asked by then.
 */
export function useConnectedAppsLoad(account: string | null): void {
  useEffect(() => {
    const { loading, load } = useConnectedApps.getState();
    if (account !== null && !loading) void load();
  }, [account]);
}
