/**
 * Disconnect, asked first. The gateway revokes the app's tokens at once; the
 * row goes when it has said so, also when it no longer knew the app. A refusal
 * keeps the dialog open with the reason under the question.
 */
import { useState } from 'react';
import { ConfirmDialog } from '../../components/Modal';
import type { ConnectedApp } from '../../lib/api';
import { strings } from '../../strings';
import { useConnectedApps } from '../../stores/connectedApps';
import { disconnectApp } from './connectedAppsApi';

interface Props {
  app: ConnectedApp;
  onClose: () => void;
}

export function DisconnectDialog({ app, onClose }: Props) {
  const remove = useConnectedApps((s) => s.remove);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await disconnectApp(app.id);
      remove(app.id);
      onClose();
    } catch {
      setError(strings.errors.generic);
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog
      open
      title={strings.connectedApps.disconnect}
      body={strings.connectedApps.disconnectConfirm(app.name)}
      confirmLabel={strings.connectedApps.disconnect}
      danger
      busy={busy}
      error={error}
      onConfirm={() => void confirm()}
      onClose={onClose}
    />
  );
}
