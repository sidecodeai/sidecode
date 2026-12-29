/**
 * A question block. It is answerable wherever the composer is — a shared
 * session included, where the device feeds the answer to the CLI's own dialog
 * (A20) — and its working state lives in the answers store, so the composer
 * submits exactly what is on screen here.
 */
import { useEffect, useId } from 'react';
import { Extra, Obj } from '../../../components/HintRow';
import type { QuestionAnswers, QuestionEvent } from '../../../protocol/types';
import { draftOf, useAnswers } from '../../../stores/answers';
import { strings } from '../../../strings';
import { cardAnswers, cardComplete } from '../answering';
import { AskButton } from '../cards/DecisionButtons';
import { answerWords, questionEnding } from '../cards/ending';
import { QuestionItem } from '../cards/QuestionItem';
import { AskHead, RequestCard } from '../cards/RequestCard';
import { useAsker } from '../cards/useAsker';
import { useBusyOption } from '../cards/useBusyOption';
import { usePendingControl } from '../pendingControls';

interface Props {
  event: QuestionEvent;
  /** The session that asks, as `<device>/<session>`. */
  sessionKey: string;
  onAnswer: (requestId: string, answers: QuestionAnswers) => Promise<void>;
}

const SUBMIT = 'submit';

export function QuestionCard({ event, sessionKey, onAnswer }: Props) {
  const { who } = useAsker(sessionKey);
  const draft = useAnswers(draftOf(event.request_id));
  const clear = useAnswers((s) => s.clear);
  const { busy, run } = useBusyOption();
  const control = usePendingControl();
  const titleId = useId();
  const pending = event.status === 'pending';

  /**
   * A question that stops being pending takes its working state with it,
   * however it ended: answered here, answered in the terminal, or expired. A
   * successful submit is only one of those, and a `secret` field said the value
   * is not stored — so nothing may be left holding one.
   */
  useEffect(() => {
    if (!pending) clear(event.request_id);
  }, [pending, event.request_id, clear]);

  // A failed answer keeps everything that was filled in: the page's banner says
  // what went wrong and the card is ready to be submitted again.
  const submit = async (): Promise<void> => {
    try {
      await onAnswer(event.request_id, cardAnswers(event, draft));
      clear(event.request_id);
    } catch {
      /* reported by the page */
    }
  };

  return (
    <RequestCard
      className="question"
      ending={pending ? null : questionEnding(event)}
      about={<Settled event={event} />}
      labelledBy={titleId}
    >
      <AskHead id={titleId} lead={strings.approvals.asks(who)} />
      {event.questions.map((question) => (
        <QuestionItem
          key={question.id}
          requestId={event.request_id}
          question={question}
          pending={pending}
          answer={event.answers?.[question.id]}
        />
      ))}
      {pending ? (
        <div className="approval-actions" ref={control}>
          <AskButton
            look="primary"
            busy={busy !== null}
            disabled={!cardComplete(event, draft)}
            onClick={() => void run(SUBMIT, submit)}
          >
            {strings.chat.submitAnswer}
          </AskButton>
        </div>
      ) : null}
    </RequestCard>
  );
}

/** Behind "You answered": the answers, and what they answer. */
function Settled({ event: { questions, answers } }: { event: QuestionEvent }) {
  const given = questions
    .map((question) => answerWords(question, answers?.[question.id]))
    .filter((words) => words !== '')
    .join(strings.approvals.separator);
  const prompt = questions.length === 1 ? questions[0]?.prompt : undefined;
  return (
    <>
      {given === '' ? null : (
        <>
          {' · '}
          <Obj title={given}>{oneLine(given)}</Obj>
        </>
      )}
      {prompt === undefined ? (
        <Extra>{strings.approvals.questions(questions.length)}</Extra>
      ) : (
        <span className="ask-aside asked" title={prompt}>{` · ${oneLine(prompt)}`}</span>
      )}
    </>
  );
}

const oneLine = (text: string): string => text.trim().replace(/\s+/g, ' ');
