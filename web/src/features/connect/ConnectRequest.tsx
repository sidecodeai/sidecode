/**
 * A71: what the card asks under its title, in the words the protocol fixes (M2–M12, M24):
 * who is asking for which account, a caution when the gateway cannot verify
 * who runs the app, what it will be able to do, where what it sends and reads
 * goes, then Cancel and Allow, and a way to sign in as someone else. Nothing
 * is focused for the person, so no key press allows by accident.
 */
import { TriangleAlert } from 'lucide-react';
import { Button } from '../../components/Button';
import { FormError } from '../../components/Field';
import type { ConnectClient } from '../../lib/api';
import { keepMarks } from '../../lib/pathMarks';
import { strings } from '../../strings';
import { useAuth } from '../../stores/auth';
import { Abilities } from './Abilities';
import { useConnectDecision } from './useConnectDecision';

interface Props {
  request: string;
  client: ConnectClient;
  account: string;
  onLeaving: () => void;
  onInvalid: () => void;
}

export function ConnectRequest({ request, client, account, onLeaving, onInvalid }: Props) {
  const s = strings.connect;
  const logout = useAuth((state) => state.logout);
  const { deciding, error, decide } = useConnectDecision(request, { onLeaving, onInvalid });
  const busy = deciding !== null;

  return (
    <>
      <p className="connect-lead">{s.asking(client.name, client.host, account)}</p>
      {client.verified ? null : (
        <p className="connect-caution">
          <TriangleAlert size={16} aria-hidden />
          <span>{s.unverified}</span>
        </p>
      )}
      <Abilities />
      <p>{s.where(client.name)}</p>
      <p>{keepMarks(s.nothingSent)}</p>
      <FormError text={error} />
      <div className="connect-actions">
        <Button disabled={busy} busy={deciding === 'cancel'} onClick={() => void decide('cancel')}>
          {s.cancel}
        </Button>
        <Button variant="primary" disabled={busy} busy={deciding === 'allow'} onClick={() => void decide('allow')}>
          {s.allow}
        </Button>
      </div>
      {/* Signing out leaves this page for the login card, which comes back
          here with the same query (`App.tsx`). */}
      <button type="button" className="card-link" disabled={busy} onClick={() => void logout().catch(() => undefined)}>
        {s.otherAccount}
      </button>
    </>
  );
}
