import { cx } from '../../../lib/cx';
import type { ApprovalOption } from '../../../protocol/types';
import { usePendingControl } from '../pendingControls';
import { takesPress } from './pressApart';

interface Props {
  /** In the order they are drawn, with the words the reader sees. */
  options: readonly ApprovalOption[];
  /** The option whose decision is on its way, if one is. */
  busy: string | null;
  onPress: (option: ApprovalOption) => void;
}

/**
 * The options a request offers, as many as it has: dark glass for the way to
 * accept, clear glass for the others, and words alone for the way to refuse.
 */
export function DecisionButtons({ options, busy, onPress }: Props) {
  const control = usePendingControl();
  return (
    <div className="approval-actions" ref={control}>
      {options.map((option) => (
        <AskButton
          key={option.id}
          look={option.style}
          busy={busy === option.id}
          disabled={busy !== null && busy !== option.id}
          onClick={() => onPress(option)}
        >
          {option.label}
        </AskButton>
      ))}
    </div>
  );
}

const LOOKS: Record<ApprovalOption['style'], string> = {
  primary: 'ink-glass',
  secondary: 'glass',
  danger: 'quiet',
};

/**
 * One button of a card. While it is busy it takes no press, and keeps the focus of whoever pressed it.
 * Nor does it take one that may have been meant for a card that has just closed (`pressApart.ts`).
 */
export function AskButton({
  look,
  busy = false,
  disabled = false,
  onClick,
  children,
}: {
  look: ApprovalOption['style'];
  busy?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: string;
}) {
  const press = (): void => {
    if (!busy && takesPress()) onClick();
  };
  return (
    <button
      type="button"
      className={cx('ask-btn', LOOKS[look] ?? LOOKS.secondary)}
      disabled={disabled}
      aria-busy={busy || undefined}
      aria-disabled={busy || undefined}
      onClick={press}
    >
      <span>{children}</span>
      {busy ? <span className="spinner" aria-hidden /> : null}
    </button>
  );
}
