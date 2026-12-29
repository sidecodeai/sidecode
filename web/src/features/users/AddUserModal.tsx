import { useState } from 'react';
import { Button } from '../../components/Button';
import { Field, FormError } from '../../components/Field';
import { Modal } from '../../components/Modal';
import { Segmented } from '../../components/Segmented';
import { ApiError, api } from '../../lib/api';
import { userErrorText } from '../../lib/accountErrors';
import { refusedAt, useRefusal, type Refusal } from '../../lib/refusal';
import type { UserRole } from '../../protocol/types';
import { roleLabel, strings } from '../../strings';

interface Props {
  onClose: () => void;
  onDone: () => Promise<void>;
}

/** The shortest password the gateway takes (PROTOCOL.md §3.1). */
const MIN_PASSWORD = 8;

/** Member first, and the default: an admin is the exception on this screen. */
const ROLES: UserRole[] = ['member', 'admin'];

/**
 * A24: the admin makes an account without waiting for anyone to register. The
 * caller mounts this only while it is open, so every opening starts empty.
 */
export function AddUserModal({ onClose, onDone }: Props) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<UserRole>('member');
  const [busy, setBusy] = useState(false);
  const { refusal, refuse, changed } = useRefusal<'username'>();

  const ready = username.trim().length > 0 && password.length >= MIN_PASSWORD;

  async function submit() {
    setBusy(true);
    refuse(null);
    try {
      await api.createUser(username.trim(), password, role);
      await onDone();
      onClose();
    } catch (err) {
      refuse(additionRefusal(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={strings.users.add}
      width={420}
      footer={
        <>
          <Button onClick={onClose}>{strings.common.cancel}</Button>
          <Button variant="primary" busy={busy} disabled={!ready} onClick={() => void submit()}>
            {strings.users.add}
          </Button>
        </>
      }
    >
      <div className="form-stack">
        <Field
          id="rc-new-username"
          label={strings.account.username}
          error={refusedAt(refusal, 'username')}
          type="text"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          value={username}
          onChange={(e) => {
            setUsername(e.target.value);
            changed('username');
          }}
        />
        <Field
          id="rc-new-user-password"
          label={strings.account.password}
          note={strings.account.passwordRule}
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <span className="label">{strings.account.role}</span>
        <Segmented
          ariaLabel={strings.account.role}
          value={role}
          onChange={setRole}
          options={ROLES.map((id) => ({ value: id, label: roleLabel(id) }))}
        />
        <FormError text={refusedAt(refusal, null)} />
      </div>
    </Modal>
  );
}

const additionRefusal = (err: unknown): Refusal<'username'> => ({
  text: userErrorText(err, strings.account.taken),
  field: err instanceof ApiError && err.code === 'conflict' ? 'username' : null,
});
