import { Check, Copy } from 'lucide-react';
import { TooltipButton } from '../../../components/TooltipButton';
import { strings } from '../../../strings';
import { useCopied } from '../useCopied';

/** Copies a text, and says so for a moment, in its icon and in its name. */
export function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, copy] = useCopied();
  return (
    <>
      <TooltipButton
        className="copy-btn"
        label={copied ? strings.steps.copied : label}
        onClick={() => copy(text)}
      >
        {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
      </TooltipButton>
      <span className="sr-only" aria-live="polite">
        {copied ? strings.steps.copied : ''}
      </span>
    </>
  );
}
