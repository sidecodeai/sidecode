import { strings } from '../../../strings';
import { usePendingControl } from '../pendingControls';
import { AskButton } from './DecisionButtons';

interface Props {
  text: string;
  busy: boolean;
  onChange: (text: string) => void;
  onSend: () => void;
  onCancel: () => void;
}

/** What should change in the plan, asked for before the agent goes on planning. */
export function PlanFeedback({ text, busy, onChange, onSend, onCancel }: Props) {
  const control = usePendingControl();
  return (
    <div className="plan-feedback" ref={control}>
      <textarea
        className="field"
        rows={3}
        autoFocus
        aria-label={strings.chat.planFeedbackLabel}
        placeholder={strings.chat.planFeedbackPlaceholder}
        value={text}
        onChange={(e) => onChange(e.target.value)}
      />
      <div className="approval-actions">
        <AskButton look="primary" busy={busy} onClick={onSend}>
          {strings.chat.planFeedbackSend}
        </AskButton>
        <AskButton look="danger" disabled={busy} onClick={onCancel}>
          {strings.chat.planFeedbackCancel}
        </AskButton>
      </div>
    </div>
  );
}
