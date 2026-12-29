/** A question an agent asks: who asks it, what is told of the answer, and which options that picked. */
import { createElement } from 'react';
import { expect } from 'vitest';
import { QuestionCard } from '../../../src/features/chat/blocks/QuestionCard';
import { answerWords, endingWords, pickedOptions, questionEnding } from '../../../src/features/chat/cards/ending';
import type { QuestionEvent } from '../../../src/protocol/types';
import { strings } from '../../../src/strings';
import { words, type InBoth } from '../bothLanguages';
import { all, inOneLine, onCard, SESSION, textAt, type Asker } from './drawnCard';

export interface Question extends Asker {
  readonly name: string;
  readonly event: QuestionEvent;
}

export function questionOf(question: Question): object {
  const { event, who } = question;
  const answer = {
    lead: words(() => strings.approvals.asks(who)),
    told: event.status === 'pending' ? undefined : toldOf(event),
    picked: event.status === 'resolved' ? pickedOf(event) : undefined,
  };
  const { told, picked = [] } = answer;
  const drawn = questionDrawn(question);
  for (const language of ['en', 'zh-Hans'] as const) {
    expect(drawn[language]).toEqual({
      line: told && inOneLine(told.how[language], told.answers?.[language], told.about[language]),
      lead: answer.lead[language],
      picked: event.questions.map((_, index) => picked[index]?.options ?? []),
    });
  }
  return answer;
}

function toldOf(event: QuestionEvent) {
  const { questions, answers } = event;
  const ending = questionEnding(event);
  const given = words(() => {
    const each = questions.map((question) => answerWords(question, answers?.[question.id]));
    return oneLine(each.filter((answer) => answer !== '').join(strings.approvals.separator));
  });
  const [first] = questions;
  return {
    ending,
    how: words(() => endingWords(ending)),
    answers: given.en === '' ? undefined : given,
    about: words(() =>
      first && questions.length === 1 ? oneLine(first.prompt) : strings.approvals.questions(questions.length),
    ),
  };
}

const oneLine = (text: string): string => text.trim().replace(/\s+/g, ' ');

const pickedOf = ({ questions, answers }: QuestionEvent) =>
  questions.map((question) => ({ question: question.id, options: pickedOptions(question, answers?.[question.id]) }));

const questionDrawn = (question: Question): InBoth<object> =>
  onCard(
    question,
    createElement(QuestionCard, { event: question.event, sessionKey: SESSION, onAnswer: () => Promise.resolve() }),
    (page) => ({
      lead: textAt(page, '.ask-lead'),
      picked: all(page, '.question-item').map((item, index) =>
        all(item, 'input:is([type=radio], [type=checkbox])').flatMap((option, place) =>
          (option as HTMLInputElement).checked ? [question.event.questions[index]?.options[place]?.id] : [],
        ),
      ),
    }),
  );
