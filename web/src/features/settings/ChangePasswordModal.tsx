import { useState } from 'react';
import { Button } from '../../components/Button';
import { Field, FormError } from '../../components/Field';
import { Modal } from '../../components/Modal';
import { passwordRefusal, type PasswordField } from '../../lib/accountErrors';
import { api } from '../../lib/api';
import { refusedAt, useRefusal } from '../../lib/refusal';
import { strings } from '../../strings';

interface Props {
  onClose: () => void;
}

/** The shortest password the gateway takes (PROTOCOL.md §3.1). */
const MIN_PASSWORD = 8;

/**
 * A24: a member changes its own password here. `admin`'s is `RC_PASSWORD` and
 * the gateway refuses it, which is why the row that opens this is a member's.
 * The caller mounts this only while it is open, so every opening starts empty.
 */
export function ChangePasswordModal({ onClose }: Props) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [busy, setBusy] = useState(false);
  const { refusal, refuse, changed } = useRefusal<PasswordField>();

  const ready = current.length > 0 && next.length >= MIN_PASSWORD;

  async function submit() {
    setBusy(true);
    refuse(null);
    try {
      await api.changePassword(current, next);
      onClose();
    } catch (err) {
      refuse(passwordRefusal(err, strings.account.passwordRule));
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title={strings.settings.changePassword}
      width={420}
      footer={
        <>
          <Button onClick={onClose}>{strings.common.cancel}</Button>
          <Button variant="primary" busy={busy} disabled={!ready} onClick={() => void submit()}>
            {strings.common.save}
          </Button>
        </>
      }
    >
      <div className="form-stack">
        <Field
          id="rc-current-password"
          label={strings.account.currentPassword}
          error={refusedAt(refusal, 'current')}
          type="password"
          autoComplete="current-password"
          value={current}
          onChange={(e) => {
            setCurrent(e.target.value);
            changed('current');
          }}
        />
        <Field
          id="rc-new-password"
          label={strings.account.newPassword}
          note={strings.account.passwordRule}
          error={refusedAt(refusal, 'next')}
          type="password"
          autoComplete="new-password"
          value={next}
          onChange={(e) => {
            setNext(e.target.value);
            changed('next');
          }}
        />
        <FormError text={refusedAt(refusal, null)} />
      </div>
    </Modal>
  );
}
