/**
 * A83 — suggested replies, the last row of Reading: what the empty field may
 * show while an agent waits for an answer. A gateway too old to suggest any
 * draws no row.
 */
import { strings } from '../../strings';
import { useConnection } from '../../stores/connection';
import { useProviderNames } from '../consent/providerNames';
import { AccountPermissionRow } from './AccountPermissionRow';
import { SuggestionsConsent } from './SuggestionsConsent';

export function SuggestionsRow() {
  const suggestions = useConnection((s) => s.suggestions);
  const name = useProviderNames().suggestions;
  if (suggestions === null) return null;
  const s = strings.settings;
  return (
    <AccountPermissionRow
      permission="suggestions"
      title={s.suggestions}
      note={s.suggestionsNote(name)}
      enabled={suggestions.enabled}
      unsupported={s.suggestionsUnsupported}
      Consent={SuggestionsConsent}
    />
  );
}
