/**
 * A33 — a device has a page: the machine's own facts, then one card per coding
 * agent it found, how each is signed in and what is left of its quota.
 * `docs/DESIGN.md` § "A device has a page".
 *
 * The hostname and the architecture live here alone: the row dropped both, and
 * this line under the title is where someone goes to check them. A device is
 * named after its hostname until somebody gives it another name, and until then
 * the title says it. No client version and no build hash, here or anywhere else
 * (A36) — a device keeps itself current, so the number is nobody's to watch.
 *
 * Rename and Revoke belong to the row and are deliberately not repeated here.
 * What is here is what went wrong: the same "Updating…" and "Update failed"
 * the row says, and the Retry the failure earns.
 */
import { useEffect, useState } from 'react';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { useParams } from 'react-router';
import { BreakableName } from '../../components/BreakableName';
import { Button } from '../../components/Button';
import { DiscLink } from '../../components/DiscLink';
import { Loading } from '../../components/Loading';
import { ConfirmDialog } from '../../components/Modal';
import { OnlineDot } from '../../components/OnlineDot';
import { cx } from '../../lib/cx';
import { useNow } from '../../lib/useNow';
import { platformLabel, strings } from '../../strings';
import type { Device } from '../../protocol/types';
import { useAuth } from '../../stores/auth';
import { selectDevice, updateNotice, useDevices } from '../../stores/devices';
import { useQuota } from '../../stores/quota';
import { AgentCard } from './AgentCard';
import { useDeviceQuota } from './useDeviceQuota';
import './device-page.css';

export function DevicePage() {
  const { deviceId } = useParams();
  const device = useDevices(selectDevice(deviceId));
  const loaded = useDevices((s) => s.loaded);
  const load = useDevices((s) => s.load);
  const requestUpdate = useDevices((s) => s.requestUpdate);
  const updateError = useDevices((s) => (deviceId ? s.updateErrors[deviceId] : undefined));
  // A22: the wheel this gateway serves, and the version a retry would install.
  const served = useAuth((s) => s.config?.client);
  const quota = useDeviceQuota(deviceId, device?.online ?? false);
  const reading = useQuota((s) => (deviceId ? s.readings[deviceId] : undefined));
  const now = useNow(30_000);
  const [retrying, setRetrying] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!loaded) void load().catch(() => undefined);
  }, [loaded, load]);

  const back = (
    <DiscLink to="/devices" label={strings.nav.backToDevices}>
      <ArrowLeft aria-hidden />
    </DiscLink>
  );

  if (!device) {
    return (
      <>
        <div className="device-page-head">{back}</div>
        {loaded ? (
          <div className="empty">
            <strong>{strings.devicePage.gone}</strong>
            {strings.devicePage.goneHint}
          </div>
        ) : (
          <Loading />
        )}
      </>
    );
  }

  const agents = device.agents.filter((agent) => agent.available);
  const notice = updateNotice(device, updateError);
  // A36: the same two reasons the row gives for a retry it cannot send.
  const blocked = !device.online
    ? strings.devices.deviceOffline
    : served === undefined
      ? strings.devices.updateNoBuild
      : null;

  return (
    <>
      <div className="page-head">
        <div className="device-page-head">
          {back}
          <div className="device-page-titles">
            <h1>
              <BreakableName name={device.name} />
            </h1>
            <p className="hint device-page-facts facts">
              {factsOf(device).map((fact, i) => (
                <span key={i}>
                  {i === 0 ? <OnlineDot online={device.online} /> : null}
                  {fact}
                </span>
              ))}
            </p>
            {notice ? (
              <div className={cx('device-page-update', notice.tone)}>
                <span>{notice.text}</span>
                {notice.tone === 'failed' ? (
                  <Button
                    small
                    className="glass"
                    disabled={blocked !== null}
                    title={blocked ?? undefined}
                    onClick={() => setRetrying(true)}
                  >
                    {strings.devices.retryUpdate}
                  </Button>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
        <Button className="glass" onClick={quota.refresh} disabled={quota.status === 'checking'}>
          <RefreshCw size={15} aria-hidden />
          {strings.devicePage.refresh}
        </Button>
      </div>

      {agents.length === 0 ? (
        <div className="empty">
          <strong>{strings.devicePage.noAgents}</strong>
          {strings.devicePage.noAgentsHint}
        </div>
      ) : (
        <ul className="device-page-agents">
          {agents.map((agent) => (
            <AgentCard
              key={agent.agent}
              agent={agent}
              accounts={quota.accounts[agent.agent] ?? agent.accounts}
              reading={reading}
              status={quota.status}
              error={quota.error}
              now={now}
            />
          ))}
        </ul>
      )}

      <ConfirmDialog
        open={retrying}
        title={strings.devices.updateTitle}
        body={strings.devices.updateBody(device.name, served?.version)}
        confirmLabel={strings.devices.updateConfirm}
        busy={busy}
        onClose={() => setRetrying(false)}
        onConfirm={async () => {
          if (served === undefined) return;
          setBusy(true);
          try {
            await requestUpdate(device.device_id, served.build);
            setRetrying(false);
          } finally {
            setBusy(false);
          }
        }}
      />
    </>
  );
}

/** What the machine says of itself, its hostname only where that is not the title over it. */
function factsOf({ name, hostname, platform, arch }: Device): string[] {
  const facts = [platformLabel(platform), arch];
  return plain(hostname) === plain(name) ? facts : [hostname, ...facts];
}

/** A name as a reader compares it: without its case and the `.local` a network adds to it. */
const plain = (name: string): string => name.trim().toLowerCase().replace(/\.local$/, '');
