/** The card of a request as the app draws it, which the answers are held to. */
import { fireEvent } from '@testing-library/react';
import type { ReactElement } from 'react';
import { textRuns } from '../../../src/features/chat/cards/textRuns';
import type { Session } from '../../../src/protocol/types';
import { useSessions } from '../../../src/stores/sessions';
import { agentLabels } from '../../../src/strings';
import type { InBoth } from '../bothLanguages';
import { onPage } from '../drawn';
import { sessionWith } from '../protocol';

export interface Asker {
  /** The agent, by the name the app has for it. */
  readonly who: string;
  /** The session's folder. */
  readonly cwd?: string;
}

/** The session that asks, as `<device>/<session>`. */
export const SESSION = 'd/s';

/**
 * What `read` finds on the card, and what the line says that a settled one has
 * closed to. Such a card is opened from there, to everything that was asked.
 */
export function onCard<T extends object>(
  { who, cwd }: Asker,
  card: ReactElement,
  read: (card: Element) => T,
): InBoth<T & { line: string | undefined }> {
  const agent = Object.keys(agentLabels).find((id) => agentLabels[id] === who) as Session['agent'];
  useSessions.setState({ sessions: { [SESSION]: sessionWith({ agent, cwd }) } });
  return onPage(card, (page) => {
    const line = page.querySelector('[aria-live] .hint-row');
    const told = line ? textAt(line, '.hint-words') : undefined;
    if (line) fireEvent.click(line);
    return { line: told, ...read(page) };
  });
}

export const all = (page: Element, selector: string): Element[] => [...page.querySelectorAll(selector)];

export const isOn = (page: Element, selector: string): boolean => page.querySelector(selector) !== null;

export const textAt = (page: Element, selector: string): string | undefined =>
  page.querySelector(selector)?.textContent ?? undefined;

/** The style of an option by the look its button has. */
const STYLES: readonly (readonly [look: string, style: string])[] = [
  ['ink-glass', 'primary'],
  ['glass', 'secondary'],
  ['quiet', 'danger'],
];

export const buttonsOn = (page: Element): object[] =>
  all(page, '.approval-actions button').map((button) => ({
    label: button.textContent,
    style: STYLES.find(([look]) => button.classList.contains(look))?.[1],
  }));

/** A text as a card draws it, with the name of every character nobody would see. */
export const seen = (text: string): string => textRuns(text).map((run) => run.text).join('');

/** The parts of a closed line, those that are there. */
export const inOneLine = (...parts: readonly (string | undefined)[]): string =>
  parts.filter((part) => part !== undefined).join(' · ');
