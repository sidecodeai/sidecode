import { Check } from 'lucide-react';
import { useId } from 'react';
import type { QuestionOption, QuestionSpec } from '../../../protocol/types';
import { draftOf, useAnswers } from '../../../stores/answers';
import { strings } from '../../../strings';
import { usePendingControl } from '../pendingControls';
import { answerWords, pickedOptions } from './ending';

interface Props {
  requestId: string;
  question: QuestionSpec;
  pending: boolean;
  /** What was answered, once it was. */
  answer: string[] | string | undefined;
}

/** One question of a card: its words, the options to pick from, and a field for an answer of one's own. */
export function QuestionItem({ requestId, question, pending, answer }: Props) {
  const draft = useAnswers(draftOf(requestId));
  const toggle = useAnswers((s) => s.toggle);
  const setText = useAnswers((s) => s.setText);
  const control = usePendingControl();
  const promptId = useId();
  const picked = pending ? (draft.selection[question.id] ?? []) : pickedOptions(question, answer);
  return (
    <div className="question-item">
      <p className="ask-title question-prompt" id={promptId}>
        {question.prompt}
      </p>
      {question.options.length > 0 ? (
        <div
          className="question-options"
          role={question.multi ? 'group' : 'radiogroup'}
          aria-labelledby={promptId}
          ref={pending ? control : undefined}
        >
          {question.options.map((option) => (
            <OptionRow
              key={option.id}
              option={option}
              multi={question.multi}
              group={promptId}
              picked={picked.includes(option.id)}
              disabled={!pending}
              onPick={() => toggle(requestId, question, option.id)}
            />
          ))}
        </div>
      ) : null}
      {pending && question.allow_text ? (
        <input
          ref={control}
          className="field"
          type={question.secret ? 'password' : 'text'}
          placeholder={
            question.secret ? strings.chat.secretPlaceholder : strings.chat.freeTextPlaceholder
          }
          value={draft.text[question.id] ?? ''}
          aria-label={question.prompt}
          onChange={(e) => setText(requestId, question.id, e.target.value)}
        />
      ) : null}
      {pending || typeof answer !== 'string' ? null : <TypedAnswer question={question} answer={answer} />}
    </div>
  );
}

/**
 * One option, the whole of its row to press. The mark at its left is a ring or
 * a box, so one or several is plain before anything is picked.
 */
function OptionRow({
  option,
  multi,
  group,
  picked,
  disabled,
  onPick,
}: {
  option: QuestionOption;
  multi: boolean;
  group: string;
  picked: boolean;
  disabled: boolean;
  onPick: () => void;
}) {
  return (
    <label className="question-option">
      <input
        type={multi ? 'checkbox' : 'radio'}
        name={group}
        checked={picked}
        disabled={disabled}
        onChange={onPick}
      />
      <span className="option-mark" aria-hidden>
        {multi ? <Check /> : null}
      </span>
      <span className="option-words">
        <span>{option.label}</span>
        {option.description ? <span className="option-note">{option.description}</span> : null}
      </span>
    </label>
  );
}

/** The words that were typed. A secret's are not drawn again: the card said they are not. */
function TypedAnswer({ question, answer }: { question: QuestionSpec; answer: string }) {
  return (
    <p className="question-typed">
      {question.secret ? strings.chat.secretPlaceholder : answerWords(question, answer)}
    </p>
  );
}
