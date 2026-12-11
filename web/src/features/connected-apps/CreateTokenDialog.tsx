/**
 * A71 Addendum 2 — Create access token, for an assistant that asks for a key
 * instead of a sign-in page. First the form, in the order the contract gives:
 * M26, the name (1–60 characters), what the assistant will be able to do and
 * where what it sends and reads goes, named by that name as the connection
 * page names an app, then Cancel and Create. Then, once, the token itself
 * with Copy and the server URL with its own, until Done: the gateway keeps
 * only a hash, so closing the dialog is the last time it can be seen. The
 * gateway's refusal of an eleventh token is said in its own words.
 */
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { Button } from '../../components/Button';
import { Modal } from '../../components/Modal';
import { ApiError, api, type CreatedToken } from '../../lib/api';
import { strings } from '../../strings';
import { useAuth } from '../../stores/auth';
import { useConnectedApps } from '../../stores/connectedApps';
import { Abilities } from '../connect/Abilities';
import { CopyField } from './CopyField';

/** The longest name the gateway takes, in characters. */
const TOKEN_NAME_MAX = 60;

/** What M9 names while the field is still empty. */
const UNNAMED = '…';

export function CreateTokenDialog({ onClose }: { onClose: () => void }) {
  const s = strings.connectedApps;
  const formId = useId();
  const nameId = useId();
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<CreatedToken | null>(null);
  const load = useConnectedApps((state) => state.load);
  const trimmed = name.trim();
  const valid = trimmed.length > 0 && [...trimmed].length <= TOKEN_NAME_MAX;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !valid) return;
    setBusy(true);
    setError(null);
    try {
      setCreated(await api.createAccessToken(trimmed));
      void load();
    } catch (err) {
      setError(refusalText(err));
    } finally {
      setBusy(false);
    }
  }

  const footer = created ? (
    <Button variant="primary" onClick={onClose}>
      {strings.common.done}
    </Button>
  ) : (
    <>
      <Button onClick={onClose}>{strings.connect.cancel}</Button>
      <Button variant="primary" type="submit" form={formId} busy={busy} disabled={!valid}>
        {s.create}
      </Button>
    </>
  );

  return (
    <Modal open onClose={onClose} title={s.createToken} width={520} footer={footer}>
      {created ? (
        <CreatedTokenView token={created.token} />
      ) : (
        <form id={formId} className="connected-apps-token-form" onSubmit={(event) => void submit(event)}>
          <p>{s.createTokenNote}</p>
          <div>
            <label className="label" htmlFor={nameId}>
              {s.tokenName}
            </label>
            <input
              id={nameId}
              className="field"
              value={name}
              maxLength={TOKEN_NAME_MAX}
              autoComplete="off"
              spellCheck={false}
              readOnly={busy}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          <Abilities />
          <p>{strings.connect.where(trimmed || UNNAMED)}</p>
          <p>{strings.connect.nothingSent}</p>
          {error === null ? null : (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
        </form>
      )}
    </Modal>
  );
}

/** The token, once, and the address to give the assistant with it; Copy is focused first. */
function CreatedTokenView({ token }: { token: string }) {
  const s = strings.connectedApps;
  const publicOrigin = useAuth((state) => state.config?.public_origin);
  const copyFirst = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    copyFirst.current?.focus();
  }, []);

  return (
    <div className="connected-apps-token-form">
      <p role="status">{s.copyTokenNow}</p>
      <CopyField label={s.accessToken} value={token} copyRef={copyFirst} />
      <CopyField label={s.serverUrl} value={serverUrl(publicOrigin)} />
    </div>
  );
}

/** `<origin>/mcp`: the gateway's public origin, or this page's where it names none. */
function serverUrl(publicOrigin: string | null | undefined): string {
  return `${(publicOrigin || window.location.origin).replace(/\/+$/, '')}/mcp`;
}

/** The gateway's own sentence for the limit of ten (409); the app's for anything else. */
function refusalText(err: unknown): string {
  if (err instanceof ApiError && err.status === 409 && err.message) return err.message;
  return strings.errors.generic;
}
