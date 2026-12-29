import { useEffect, useMemo, useState } from 'react';
import { Plus } from 'lucide-react';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Loading } from '../../components/Loading';
import { ConfirmDialog, Modal } from '../../components/Modal';
import { strings } from '../../strings';
import { useAuth } from '../../stores/auth';
import { useDevices } from '../../stores/devices';
import { useSessions } from '../../stores/sessions';
import type { Device } from '../../protocol/types';
import { AddDeviceModal } from './AddDeviceModal';
import { DeviceRow } from './DeviceRow';
import './devices.css';

export function DevicesPage() {
  const devices = useDevices((s) => s.devices);
  const loaded = useDevices((s) => s.loaded);
  const load = useDevices((s) => s.load);
  const rename = useDevices((s) => s.rename);
  const revoke = useDevices((s) => s.revoke);
  const requestUpdate = useDevices((s) => s.requestUpdate);
  const updateErrors = useDevices((s) => s.updateErrors);
  const sessions = useSessions((s) => s.sessions);
  const sessionsLoaded = useSessions((s) => s.loaded);
  // A22: the wheel this gateway serves, and the version it installs. Absent in
  // a developer checkout; the version alone is absent from an older gateway.
  const served = useAuth((s) => s.config?.client);

  const [adding, setAdding] = useState(false);
  const [renaming, setRenaming] = useState<Device | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [revoking, setRevoking] = useState<Device | null>(null);
  // A36: the only update an app asks for is a retry of one that failed.
  const [retrying, setRetrying] = useState<Device | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!loaded) void load().catch(() => undefined);
  }, [loaded, load]);

  const sessionCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const session of Object.values(sessions)) {
      if (session.archived) continue;
      counts[session.device_id] = (counts[session.device_id] ?? 0) + 1;
    }
    return counts;
  }, [sessions]);

  const onlineCount = devices.filter((d) => d.online).length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{strings.devices.title}</h1>
          {/* A blank line keeps the head as tall as it will be. */}
          <p className="hint">
            {loaded ? strings.devices.subtitleCount(onlineCount, devices.length) : '\u00a0'}
          </p>
        </div>
        <Button variant="primary" onClick={() => setAdding(true)}>
          <Plus size={15} aria-hidden />
          {strings.devices.add}
        </Button>
      </div>

      {!loaded ? (
        <Loading />
      ) : devices.length === 0 ? (
        <div className="empty">
          <strong>{strings.devices.empty}</strong>
          {strings.devices.emptyHint}
        </div>
      ) : (
        <ul className="device-list">
          {devices.map((device) => (
            <DeviceRow
              key={device.device_id}
              device={device}
              sessionCount={sessionsLoaded ? (sessionCounts[device.device_id] ?? 0) : null}
              served={served}
              updateError={updateErrors[device.device_id]}
              onRename={() => {
                setRenaming(device);
                setRenameValue(device.name);
              }}
              onRetryUpdate={() => setRetrying(device)}
              onRevoke={() => setRevoking(device)}
            />
          ))}
        </ul>
      )}

      <AddDeviceModal open={adding} onClose={() => setAdding(false)} />

      <Modal
        open={renaming !== null}
        onClose={() => setRenaming(null)}
        title={strings.devices.renameTitle}
        width={420}
        footer={
          <>
            <Button onClick={() => setRenaming(null)}>{strings.common.cancel}</Button>
            <Button
              variant="primary"
              busy={busy}
              disabled={renameValue.trim().length === 0}
              onClick={async () => {
                if (!renaming) return;
                setBusy(true);
                try {
                  await rename(renaming.device_id, renameValue.trim());
                  setRenaming(null);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {strings.common.save}
            </Button>
          </>
        }
      >
        <Field
          id="rc-rename"
          label={strings.devices.renameLabel}
          value={renameValue}
          onChange={(e) => setRenameValue(e.target.value)}
        />
      </Modal>

      <ConfirmDialog
        open={retrying !== null}
        title={strings.devices.updateTitle}
        body={retrying ? strings.devices.updateBody(retrying.name, served?.version) : ''}
        confirmLabel={strings.devices.updateConfirm}
        busy={busy}
        onClose={() => setRetrying(null)}
        onConfirm={async () => {
          if (!retrying || served === undefined) return;
          setBusy(true);
          try {
            await requestUpdate(retrying.device_id, served.build);
            setRetrying(null);
          } finally {
            setBusy(false);
          }
        }}
      />

      <ConfirmDialog
        open={revoking !== null}
        title={strings.devices.revokeTitle}
        body={revoking ? strings.devices.revokeBody(revoking.name) : ''}
        confirmLabel={strings.devices.revokeConfirm}
        danger
        busy={busy}
        onClose={() => setRevoking(null)}
        onConfirm={async () => {
          if (!revoking) return;
          setBusy(true);
          try {
            await revoke(revoking.device_id);
            setRevoking(null);
          } finally {
            setBusy(false);
          }
        }}
      />
    </>
  );
}
