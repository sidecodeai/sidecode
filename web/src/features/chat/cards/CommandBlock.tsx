import { Check, Copy } from 'lucide-react';
import { useEffect, useState } from 'react';
import { TooltipButton } from '../../../components/TooltipButton';
import { copyText } from '../../../lib/clipboard';
import { strings } from '../../../strings';
import { AskText } from './AskText';

/** The whole command, as it will run. */
export function CommandBlock({ command }: { command: string }) {
  return (
    <div className="ask-command squircle">
      <AskText text={command}>
        <CopyButton text={command} />
      </AskText>
    </div>
  );
}

/** How long the button says that it copied. */
const COPIED_MS = 1600;

/** Copies the command as it is, its unseen characters included. */
function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPIED_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);
  return (
    <TooltipButton
      className="ask-copy"
      label={copied ? strings.steps.copied : strings.steps.copy}
      onClick={() => void copyText(text).then(() => setCopied(true))}
    >
      {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
    </TooltipButton>
  );
}
