/**
 * A62, A83 — a permission the account gives for something its gateway does with
 * a model: a switch with the sentence that says what turning it on sends. The
 * switch shows what the account stored, and moves when the gateway has
 * answered; a refusal is said in place of the sentence.
 *
 * Turning off is always possible while it is on, whatever the gateway says, and
 * writes at once. Turning on shows the disclosure first and writes nothing until
 * the person agrees, and only on a gateway that has the model; one without draws
 * the off switch disabled, and says so.
 */
import { useState, type ComponentType } from 'react';
import { Switch } from '../../components/Switch';
import { strings } from '../../strings';
import { usePreferences, type AccountPermission } from '../../stores/preferences';
import { SettingsRow } from './SettingsRow';

interface Props {
  permission: AccountPermission;
  title: string;
  /** What it does, what it sends and to whom. */
  note: string;
  /** Whether the gateway has the model, and what is said where it has none. */
  enabled: boolean;
  unsupported: string;
  /** The disclosure, which writes the permission. */
  Consent: ComponentType<{ open: boolean; onClose: () => void }>;
}

export function AccountPermissionRow({
  permission,
  title,
  note,
  enabled,
  unsupported,
  Consent,
}: Props) {
  const preferences = usePreferences((s) => s.preferences);
  const [consenting, setConsenting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const on = preferences?.[permission] === true;
  // Nothing to write to on a gateway that holds no preferences, and nothing to
  // turn on where the gateway has no model for it.
  const disabled = preferences === undefined || busy || (!on && !enabled);

  const turnOff = () => {
    setBusy(true);
    usePreferences
      .getState()
      .setPermission(permission, false)
      .catch(() => setError(strings.errors.setFailed))
      .finally(() => setBusy(false));
  };

  return (
    <>
      <SettingsRow
        title={title}
        sentence={error ?? (enabled ? note : unsupported)}
        target
        control={
          <Switch
            label={title}
            checked={on}
            disabled={disabled}
            onChange={(next) => {
              setError(null);
              if (!next) turnOff();
              else setConsenting(true);
            }}
          />
        }
      />
      <Consent open={consenting} onClose={() => setConsenting(false)} />
    </>
  );
}
