import { useEffect, useState } from 'react';
import { copyText } from '../../lib/clipboard';

/** How long a control says it copied, as the pairing dialog's does. */
const COPIED_MS = 1400;

/** Copying, and whether something was copied a moment ago, for the control to say so. */
export function useCopied(): [copied: boolean, copy: (text: string) => void] {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPIED_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);

  return [copied, (text) => void copyText(text).then(() => setCopied(true))];
}
