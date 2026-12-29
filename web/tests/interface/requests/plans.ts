/** A plan to approve: its title where the plan does not say it, whether it is folded, and what is told of it. */
import { createElement } from 'react';
import { expect } from 'vitest';
import { ApprovalCard } from '../../../src/features/chat/blocks/ApprovalCard';
import { approvalEnding, endingWords } from '../../../src/features/chat/cards/ending';
import { isLongPlan, planTitle, startsWithTitle } from '../../../src/features/chat/cards/planText';
import { useMarkdownRenderer } from '../../../src/features/chat/markdownRenderer';
import type { ApprovalOption } from '../../../src/protocol/types';
import { strings } from '../../../src/strings';
import { words } from '../bothLanguages';
import type { Question } from './approval';
import { buttonsOf } from './buttons';
import { buttonsOn, inOneLine, isOn, onCard, SESSION, textAt } from './drawnCard';

export function planOf(question: Question): object {
  const { event, who } = question;
  const plan = typeof event.input?.plan === 'string' ? event.input.plan : '';
  const title = planTitle(event);
  const answer = {
    lead: words(() => strings.approvals.plan(who)),
    title: startsWithTitle(plan, title) ? undefined : title,
    folded: isLongPlan(plan) || undefined,
    cut: event.plan_truncated,
    buttons: buttonsOf(event, labelOf),
    told: event.status === 'pending' ? undefined : toldOf(question, title),
  };
  const drawn = planDrawn(question);
  for (const language of ['en', 'zh-Hans'] as const) {
    const { told, buttons = [] } = answer;
    expect(drawn[language]).toEqual({
      line: told && inOneLine(told.how[language], told.title, told.choice?.[language]),
      lead: answer.lead[language],
      title: answer.title,
      isFolded: answer.folded === true,
      isCut: answer.cut === true,
      buttons: buttons.map(({ label, style }) => ({ label: label[language], style })),
    });
  }
  return answer;
}

const labelOf = ({ id, label }: ApprovalOption): string => strings.chat.planOptions[id] ?? label;

function toldOf({ event }: Question, title: string) {
  const { ending, choice } = approvalEnding(event);
  return {
    ending,
    how: words(() => endingWords(ending)),
    title: title === '' ? undefined : title,
    choice: choice ? words(() => labelOf(choice)) : undefined,
  };
}

const planDrawn = (question: Question) => {
  // How Markdown is drawn is no part of this, and its renderer would arrive after the card.
  useMarkdownRenderer.setState({ Markdown: ({ text }) => text });
  const card = createElement(ApprovalCard, {
    event: question.event,
    sessionKey: SESSION,
    onDecide: () => Promise.resolve(),
  });
  return onCard(question, card, (page) => ({
    lead: textAt(page, '.ask-lead'),
    title: textAt(page, '.ask-title'),
    isFolded: isOn(page, '.plan-body.folded') && isOn(page, '.plan-toggle'),
    isCut: textAt(page, '.ask-note') === strings.chat.planTruncated,
    buttons: buttonsOn(page),
  }));
};
