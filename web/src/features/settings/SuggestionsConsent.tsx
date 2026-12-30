/**
 * A83, A65 — the disclosure before suggested replies are turned on: what they
 * are, what is sent, to which model provider and when, that none is ever sent
 * by itself, what to be careful of, and that the permission is the account's.
 * Agree and continue writes the account's `suggestions: true`, and no
 * suggestion is asked for before that; Not now writes nothing.
 */
import { strings } from '../../strings';
import { usePreferences } from '../../stores/preferences';
import { ConsentDialog } from '../consent/ConsentDialog';
import { useProviderNames } from '../consent/providerNames';

interface Props {
  open: boolean;
  /** Closed: agreed and written, or not now. */
  onClose: () => void;
}

export function SuggestionsConsent({ open, onClose }: Props) {
  const name = useProviderNames().suggestions;
  const c = strings.settings.suggestionsConsent;
  return (
    <ConsentDialog
      open={open}
      title={c.title}
      lead={c.lead}
      points={[c.sends(name), c.yours, c.caution]}
      paragraphs={[c.account]}
      onAgree={() => usePreferences.getState().setPermission('suggestions', true)}
      onClose={onClose}
    />
  );
}
