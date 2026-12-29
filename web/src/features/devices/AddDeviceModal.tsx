import { useCallback, useEffect, useRef, useState } from 'react';
import { Button } from '../../components/Button';
import { FormError } from '../../components/Field';
import { Modal } from '../../components/Modal';
import { WholeSentence } from '../../components/WholeSentence';
import { api, type PairingResponse } from '../../lib/api';
import { copyText } from '../../lib/clipboard';
import { clock } from '../../lib/format';
import { strings } from '../../strings';
import { useAuth } from '../../stores/auth';
import { useConnection } from '../../stores/connection';
import { useNow } from '../../lib/useNow';
import { CommandLine } from './CommandLine';
import { PairingSteps } from './PairingProgress';
import { usePairingProgress } from './usePairingProgress';

/**
 * The one command to run on the host. The gateway hands out `install.macos` and
 * `install.linux` so a platform whose command really differs can be added
 * without a wire change, but the two are the same string today: the installer
 * tells macOS from Linux itself with `uname`. So the modal reads one of them and
 * asks nobody which platform they are on.
 */
const installCommand = (pairing: PairingResponse | null): string => pairing?.install.macos ?? '';

/** Mounted only while open so each visit requests exactly one pairing code. */
export function AddDeviceModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  if (!open) return null;
  return <AddDevice onClose={onClose} />;
}

function AddDevice({ onClose }: { onClose: () => void }) {
  const [pairing, setPairing] = useState<PairingResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const [copied, setCopied] = useState<'code' | 'scan' | null>(null);
  const [attempt, setAttempt] = useState(0);

  // The address the gateway gives itself, as in its own command; this page's until it is known.
  const origin = useAuth((s) => s.config?.public_origin) || window.location.origin;
  const clearPairing = useConnection((s) => s.clearPairing);
  const clockSkewMs = useConnection((s) => s.clockSkewMs);
  const now = useNow(500);
  // The dialog requests the code on mount, so this is when listening started.
  const [openedAt] = useState(() => Date.now());

  useEffect(() => {
    let cancelled = false;
    void api
      .createPairing()
      .then((response) => {
        if (!cancelled) setPairing(response);
        // The dialog was closed while the code was on its way.
        else void api.cancelPairing(response.code).catch(() => undefined);
      })
      .catch(() => {
        if (!cancelled) setError(strings.pairing.createFailed);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const { connected } = usePairingProgress(pairing?.code ?? null);

  // The install command is what the person does next, so its Copy takes focus
  // the moment a code arrives, a new one included. The dialog puts focus on the
  // first control that is enabled when it opens, which cannot be this one: it is
  // disabled until there is something to copy.
  const copyCommand = useRef<HTMLButtonElement>(null);
  const command = installCommand(pairing);
  useEffect(() => {
    if (command) copyCommand.current?.focus();
  }, [command]);

  const close = useCallback(() => {
    if (pairing && !connected) void api.cancelPairing(pairing.code).catch(() => undefined);
    clearPairing();
    onClose();
  }, [pairing, connected, clearPairing, onClose]);

  // `expires_at` is a gateway timestamp, so compare it against the gateway clock.
  const serverNow = now + clockSkewMs;
  const remaining = pairing ? Math.max(0, pairing.expires_at - serverNow) : 0;
  const expired = pairing !== null && remaining === 0 && !connected;
  const scanCommand = strings.pairing.scanCommand(origin);

  return (
    <Modal
      open
      onClose={close}
      title={strings.pairing.title}
      width={580}
      footer={
        <>
          <Button onClick={close}>{strings.common.cancel}</Button>
          <Button variant="primary" disabled={!connected} onClick={close}>
            {strings.common.continue}
          </Button>
        </>
      }
    >
      <p className="hint pairing-intro">{strings.pairing.intro}</p>
      {/* A65: where the messages go once the device is paired, and who sends them to an AI service. */}
      <p className="hint pairing-intro">{strings.pairing.aiNote}</p>

      <FormError text={error} />

      <div className="pair-command">
        <CommandLine command={command || ' '} />
        <div className="pair-command-foot">
          <div className="pair-command-code">
            <span className="mono pair-code">{pairing?.code ?? '—'}</span>
            <span className="hint">
              {strings.pairing.singleUse} ·{' '}
              {expired ? strings.pairing.expired : strings.pairing.expiresIn(clock(remaining))}
            </span>
            {expired ? (
              <button type="button" className="link-btn" onClick={() => setAttempt((n) => n + 1)}>
                {strings.pairing.newCode}
              </button>
            ) : null}
          </div>
          <Button
            ref={copyCommand}
            small
            widest={strings.common.copied}
            disabled={!command}
            onClick={async () => {
              await copyText(command);
              setCopied('code');
              window.setTimeout(() => setCopied(null), 1400);
            }}
          >
            {copied === 'code' ? strings.common.copied : strings.common.copy}
          </Button>
        </div>
      </div>

      <PairingSteps code={pairing?.code ?? null} openedAt={openedAt} />

      <section className="pair-scan">
        <h3 className="pair-scan-title">{strings.pairing.scanTitle}</h3>
        <div className="pair-scan-command">
          <CommandLine command={scanCommand} />
          <Button
            small
            widest={strings.common.copied}
            onClick={async () => {
              await copyText(scanCommand);
              setCopied('scan');
              window.setTimeout(() => setCopied(null), 1400);
            }}
          >
            {copied === 'scan' ? strings.common.copied : strings.common.copy}
          </Button>
        </div>
        <p className="hint">{strings.pairing.scanBody}</p>
      </section>

      <p className="pair-manual">
        {strings.pairing.noCurl}{' '}
        <button type="button" className="link-btn" onClick={() => setManual((v) => !v)}>
          {strings.pairing.manualInstall}
        </button>
      </p>

      {manual ? (
        <ol className="pair-manual-steps">
          {strings.pairing.manualSteps.map((line) => (
            <li key={line}>
              <WholeSentence text={line} />
            </li>
          ))}
          <li>
            <CommandLine
              command={strings.pairing.manualPairCommand(origin, pairing?.code ?? 'RC-XXXX-XXXX')}
            />
          </li>
        </ol>
      ) : null}
    </Modal>
  );
}
