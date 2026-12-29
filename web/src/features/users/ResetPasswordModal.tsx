import { useState } from 'react';
import { Button } from '../../components/Button';
import { Field, FormError } from '../../components/Field';
import { Modal } from '../../components/Modal';
import { ApiError, api } from '../../lib/api';
import { userErrorText } from '../../lib/accountErrors';
import { refusedAt, useRefusal, type Refusal } from '../../lib/refusal';
import { strings } from '../../strings';

interface Props {
  username: string;
  onClose: () => void;
  onDone: () => Promise<void>;
}

/** The shortest password the gateway takes (PROTOCOL.md §3.1). */
const MIN_PASSWORD = 8;

/**
 * A24: the admin sets a member's password outright. It never asks for the old
 * one — the admin does not have it — and the account's open sign-ins stay valid.
 */
export function ResetPasswordModal({ username, onClose, onDone }: Props) {
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const { refusal, refuse, changed } = useRefusal<'password'>();

  async function submit() {
    setBusy(true);
    refuse(null);
    try {
      await api.patchUser(username, { password });
      await onDone();
      onClose();
    } catch (err) {
      refuse(resetRefusal(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={strings.users.resetPasswordTitle(username)}
      width={420}
      footer={
        <>
          <Button onClick={onClose}>{strings.common.cancel}</Button>
          <Button
            variant="primary"
            busy={busy}
            disabled={password.length < MIN_PASSWORD}
            onClick={() => void submit()}
          >
            {strings.common.save}
          </Button>
        </>
      }
    >
      <div className="form-stack">
        <Field
          id="rc-reset-password"
          label={strings.account.newPassword}
          note={strings.account.passwordRule}
          error={refusedAt(refusal, 'password')}
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            changed('password');
          }}
        />
        <FormError text={refusedAt(refusal, null)} />
      </div>
    </Modal>
  );
}

/** The password is all it sends, so what the gateway will not take is told that rule alone. */
const resetRefusal = (err: unknown): Refusal<'password'> =>
  err instanceof ApiError && err.code === 'bad_request'
    ? { text: strings.account.passwordRule, field: 'password' }
    : { text: userErrorText(err, strings.account.notAllowed), field: null };
