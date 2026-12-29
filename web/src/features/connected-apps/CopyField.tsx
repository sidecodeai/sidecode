/**
 * A value to copy, under its label: the value whole, wrapping anywhere, and
 * Copy beside it, which says Copied for a moment once it has.
 */
import { useEffect, useId, useState, type Ref } from 'react';
import { Button } from '../../components/Button';
import { copyText } from '../../lib/clipboard';
import { strings } from '../../strings';

interface Props {
  label: string;
  value: string;
  /** The Copy button, for a caller that focuses it. */
  copyRef?: Ref<HTMLButtonElement>;
}

/** How long Copy reads Copied, as the pairing dialog's does. */
const COPIED_MS = 1400;

export function CopyField({ label, value, copyRef }: Props) {
  const labelId = useId();
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPIED_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);

  return (
    <div className="connected-apps-copy">
      <span id={labelId} className="label">
        {label}
      </span>
      <div className="connected-apps-copy-row">
        <code className="connected-apps-copy-value" aria-labelledby={labelId}>
          {value}
        </code>
        <Button
          ref={copyRef}
          small
          widest={strings.common.copied}
          aria-describedby={labelId}
          onClick={async () => {
            await copyText(value);
            setCopied(true);
          }}
        >
          {copied ? strings.common.copied : strings.common.copy}
        </Button>
      </div>
    </div>
  );
}
