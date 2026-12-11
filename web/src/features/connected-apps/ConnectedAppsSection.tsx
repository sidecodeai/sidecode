/**
 * A71 — Settings › Connected apps: what the section is for, then the apps the
 * account connected through MCP and its access tokens on one surface, each
 * with Disconnect, which asks first, and under them Create access token
 * (Addendum 2). Until the gateway has answered, the app's spinner; a list it
 * could not read is said in the app's words, with Retry.
 */
import { useState } from 'react';
import type { ConnectedApp } from '../../lib/api';
import { strings } from '../../strings';
import { useConnectedApps } from '../../stores/connectedApps';
import { SettingsGroup } from '../settings/SettingsGroup';
import { SettingsActionRow } from '../settings/SettingsRow';
import { ConnectedAppRow } from './ConnectedAppRow';
import { CreateTokenDialog } from './CreateTokenDialog';
import { DisconnectDialog } from './DisconnectDialog';
import './connected-apps.css';

export function ConnectedAppsSection() {
  const [leaving, setLeaving] = useState<ConnectedApp | null>(null);
  const [creating, setCreating] = useState(false);
  const listed = useConnectedApps((s) => s.status === 'listed');

  return (
    <div className="connected-apps">
      <p className="connected-apps-intro">{strings.connectedApps.intro}</p>
      <SettingsGroup>
        <ConnectedAppsBody onDisconnect={setLeaving} />
      </SettingsGroup>
      {listed ? (
        <SettingsGroup>
          <SettingsActionRow
            title={strings.connectedApps.createToken}
            sentence={strings.connectedApps.createTokenNote}
            onPress={() => setCreating(true)}
          />
        </SettingsGroup>
      ) : null}
      {leaving ? <DisconnectDialog app={leaving} onClose={() => setLeaving(null)} /> : null}
      {creating ? <CreateTokenDialog onClose={() => setCreating(false)} /> : null}
    </div>
  );
}

function ConnectedAppsBody({ onDisconnect }: { onDisconnect: (app: ConnectedApp) => void }) {
  const status = useConnectedApps((s) => s.status);
  const loading = useConnectedApps((s) => s.loading);
  const apps = useConnectedApps((s) => s.apps);
  const load = useConnectedApps((s) => s.load);

  if (status === 'unknown' || status === 'absent' || (status === 'failed' && loading)) {
    return (
      <div className="connected-apps-note" aria-busy="true">
        <span className="spinner" aria-hidden />
        <span className="sr-only">{strings.common.loading}</span>
      </div>
    );
  }
  if (status === 'failed') {
    return (
      <div className="connected-apps-note">
        <span role="alert">{strings.errors.generic}</span>
        <button type="button" className="btn small" onClick={() => void load()}>
          {strings.common.retry}
        </button>
      </div>
    );
  }
  if (apps.length === 0) {
    return <p className="connected-apps-note">{strings.connectedApps.empty}</p>;
  }
  return (
    <ul className="connected-apps-list">
      {apps.map((app) => (
        <ConnectedAppRow key={app.id} app={app} onDisconnect={() => onDisconnect(app)} />
      ))}
    </ul>
  );
}
