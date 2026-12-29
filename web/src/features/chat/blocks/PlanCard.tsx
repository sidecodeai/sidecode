/**
 * A54 — a plan Claude wants approved. The plan is Markdown in `input.plan`;
 * the options are Claude Code's own choices. "Keep planning" opens a field for
 * what to change, and sends it as the approval's `message`; without one the
 * turn is interrupted, as Escape does in the terminal.
 */
import { useId, useState } from 'react';
import { Obj } from '../../../components/HintRow';
import { cx } from '../../../lib/cx';
import type { ApprovalEvent, ApprovalOption } from '../../../protocol/types';
import { strings } from '../../../strings';
import { DecisionButtons } from '../cards/DecisionButtons';
import { approvalEnding, byStyle } from '../cards/ending';
import { PlanFeedback } from '../cards/PlanFeedback';
import { isLongPlan, planTitle, startsWithTitle } from '../cards/planText';
import { AskHead, RequestCard } from '../cards/RequestCard';
import { useAsker } from '../cards/useAsker';
import { useBusyOption } from '../cards/useBusyOption';
import { MarkdownText } from '../MarkdownText';

interface Props {
  event: ApprovalEvent;
  sessionKey: string;
  onDecide: (requestId: string, optionId: string, message?: string) => Promise<void>;
}

const KEEP_PLANNING = 'plan_keep';

/** The options the plan card knows have words in the reader's language. */
const planLabel = (option: ApprovalOption): string =>
  strings.chat.planOptions[option.id] ?? option.label;

export function PlanCard({ event, sessionKey, onDecide }: Props) {
  const { who } = useAsker(sessionKey);
  const { busy, run } = useBusyOption();
  const [giving, setGiving] = useState(false);
  const [feedback, setFeedback] = useState('');
  const titleId = useId();
  const pending = event.status === 'pending';
  const { ending, choice } = approvalEnding(event);
  const plan = typeof event.input?.plan === 'string' ? event.input.plan : '';
  const title = planTitle(event);

  const decide = (optionId: string, message?: string): void =>
    void run(optionId, () => onDecide(event.request_id, optionId, message));

  return (
    <RequestCard
      className="approval plan"
      ending={pending ? null : ending}
      about={
        <>
          {title === '' ? null : ' · '}
          <Obj title={title}>{title}</Obj>
          {choice ? <span className="ask-aside">{` · ${planLabel(choice)}`}</span> : null}
        </>
      }
      labelledBy={titleId}
    >
      <AskHead
        id={titleId}
        lead={strings.approvals.plan(who)}
        title={startsWithTitle(plan, title) ? undefined : title}
      />
      <PlanBody plan={plan} />
      {event.plan_truncated ? <p className="ask-note">{strings.chat.planTruncated}</p> : null}
      {pending && giving ? (
        <PlanFeedback
          text={feedback}
          busy={busy !== null}
          onChange={setFeedback}
          onSend={() => decide(KEEP_PLANNING, feedback.trim() || undefined)}
          onCancel={() => setGiving(false)}
        />
      ) : pending ? (
        <DecisionButtons
          options={byStyle(event.options).map((o) => ({ ...o, label: planLabel(o) }))}
          busy={busy}
          onPress={(option) => (option.id === KEEP_PLANNING ? setGiving(true) : decide(option.id))}
        />
      ) : null}
    </RequestCard>
  );
}

/** The plan as the agent wrote it, a long one folded until it is asked for whole. */
function PlanBody({ plan }: { plan: string }) {
  const [open, setOpen] = useState(false);
  const long = isLongPlan(plan);
  return (
    <>
      <div className={cx('plan-body', long && !open && 'folded')}>
        <MarkdownText text={plan} />
      </div>
      {long ? (
        <button
          type="button"
          className="ask-more plan-toggle"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? strings.chat.planCollapse : strings.chat.planShowFull}
        </button>
      ) : null}
    </>
  );
}
