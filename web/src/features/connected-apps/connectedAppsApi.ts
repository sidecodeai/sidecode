/**
 * A71: the gateway's list of the apps connected to the account through MCP,
 * and Disconnect. A gateway without the connector — one too old for it, or one
 * whose operator turned it off — answers 404, and Settings then has no such
 * section; any other failure is one Settings says and offers to retry.
 */
import { ApiError, api, type ConnectedApp } from '../../lib/api';

export type ConnectedAppsAnswer =
  | { status: 'absent' }
  | { status: 'failed' }
  | { status: 'listed'; apps: ConnectedApp[] };

export async function fetchConnectedApps(): Promise<ConnectedAppsAnswer> {
  try {
    const body = await api.connectedApps();
    return Array.isArray(body?.apps) ? { status: 'listed', apps: body.apps } : { status: 'failed' };
  } catch (err) {
    return err instanceof ApiError && err.status === 404 ? { status: 'absent' } : { status: 'failed' };
  }
}

/** Resolves once the app is gone, also when the gateway no longer knew it. */
export async function disconnectApp(id: string): Promise<void> {
  try {
    await api.disconnectApp(id);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return;
    throw err;
  }
}
