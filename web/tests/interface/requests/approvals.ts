/** What an agent wants to do: the card a person decides on, and the line it closes to. */
import { createElement } from 'react';
import { expect } from 'vitest';
import { ApprovalCard } from '../../../src/features/chat/blocks/ApprovalCard';
import type { InterfaceLanguage } from '../../../src/protocol/types';
import type { InBoth } from '../bothLanguages';
import { filled, type Sentence } from '../sentences';
import type { Question } from './approval';
import { cardOf, type Card } from './card';
import { all, buttonsOn, inOneLine, isOn, onCard, seen, SESSION, textAt } from './drawnCard';
import { toldOf, type Told } from './told';

export function approvalOf(question: Question): object {
  const card = cardOf(question);
  const told = toldOf(question.event);
  const { en, 'zh-Hans': chinese } = drawn(question);
  expect(en).toEqual(said(card, told, 'en'));
  expect(chinese).toEqual(said(card, told, 'zh-Hans'));
  return { card, told };
}

/** The card part by part, read off the page. */
const drawn = (question: Question): InBoth<object> =>
  onCard(
    question,
    createElement(ApprovalCard, { event: question.event, sessionKey: SESSION, onDecide: () => Promise.resolve() }),
    (page) => ({
      lead: textAt(page, '.ask-lead'),
      title: textAt(page, '.ask-title'),
      command: textAt(page, '.ask-command .ask-text'),
      access: all(page, '.ask-grants li').map((line) => line.textContent),
      inFull: textAt(page, '.ask-object'),
      hasChange: isOn(page, '.ask-change'),
      notes: notesOn(page),
      fields: all(page, '.ask-fields > li').map((field) => textAt(field, '.ask-name') + ' ' + textAt(field, '.ask-text')),
      isCut: isOn(page, '.ask-note .ask-link'),
      folder: textAt(page, '.ask-place .facts > span'),
      hasDetails: isOn(page, '.ask-details-toggle'),
      buttons: buttonsOn(page),
    }),
  );

/** What makes the request more than it looks. The line that says it was cut has the same look, and a link. */
const notesOn = (page: Element): object[] =>
  all(page, '.ask-note')
    .filter((line) => !isOn(line, '.ask-link'))
    .flatMap((line) => all(line, '.facts > span'))
    .map((note) => ({ text: note.textContent, isWarning: isOn(note, '.ask-warning') }));

/** The same, as the parts of the answer have it. */
function said(card: Card, told: Told | undefined, language: InterfaceLanguage): object {
  const inWords = (sentence: Sentence): string => seen(filled(sentence, language));
  const { title, reason, command, inFull, folder } = card;
  return {
    line: told && inOneLine(told.how[language], inWords(told.what), told.choice?.[language]),
    lead: card.lead?.[language],
    title: title ? inWords(title) : seen(reason ?? ''),
    command: command && lines(command),
    access: (card.access ?? []).map(inWords),
    inFull: inFull && inWords(inFull),
    hasChange: card.change !== undefined,
    notes: (card.notes ?? []).map(({ says, warning }) => ({ text: inWords(says), isWarning: warning === true })),
    fields: (card.fields ?? []).map(({ name, text }) => `${seen(name)}: ${lines(text)}`),
    isCut: card.cut === true,
    folder: folder && seen(folder),
    hasDetails: card.details === true,
    buttons: (card.buttons ?? []).map(({ label, style }) => ({ label: label[language], style })),
  };
}

/** Each line of a text a person decides on ends in a break, the last one too. */
const lines = (text: string): string => `${seen(text)}\n`;
