/** How a request to the person ended, and by whose choice. */
import type {
  ApprovalEvent,
  ApprovalOption,
  QuestionEvent,
  QuestionSpec,
} from '../../../protocol/types';
import { strings } from '../../../strings';

export type Ending =
  | 'allowed'
  | 'refused'
  /** By an option nobody here knows: its name has to say what it did. */
  | 'chosen'
  | 'answeredByMe'
  /** Settled, by a device that does not say how. */
  | 'answered'
  | 'byTerminal'
  | 'byPolicy'
  | 'expired';

export interface ApprovalEnding {
  ending: Ending;
  /** The option taken; null where there was none, or nobody knows which. */
  choice: ApprovalOption | null;
}

/** A11: the id of a shared request answered in the terminal, which matches no option on purpose. */
const ELSEWHERE = 'elsewhere';

/**
 * What the options do that are known here, by the ids the devices and the agents give them. The look of a
 * button is no proof of it: "Stop the turn" and "Reject always" look like one more way to allow, and the main
 * one of a plan may ask for a shorter plan. "You allowed" has to be certain, so an id that is not here is never
 * said to have allowed anything.
 *
 * These are the plain ways, of which "You allowed" and "You refused" say everything.
 */
const PLAIN = new Map<string, Ending>([
  ['allow', 'allowed'],
  ['allow_once', 'allowed'],
  ['accept', 'allowed'],
  ['deny', 'refused'],
  ['decline', 'refused'],
  ['reject', 'refused'],
  ['reject_once', 'refused'],
]);

/** These do more than that, or something beside it, which their names say. */
const FURTHER = new Map<string, Ending>([
  ['allow_session', 'allowed'],
  ['allow_always', 'allowed'],
  ['always_allow', 'allowed'],
  ['acceptForSession', 'allowed'],
  ['plan_accept_edits', 'allowed'],
  ['plan_manual', 'allowed'],
  ['cancel', 'refused'],
  ['reject_always', 'refused'],
  ['always_reject', 'refused'],
  ['plan_keep', 'refused'],
  ['plan_shorten', 'refused'],
]);

/** Grok Build writes its ids with hyphens. */
const idOf = ({ id }: ApprovalOption): string => id.replaceAll('-', '_');

export function approvalEnding(event: ApprovalEvent): ApprovalEnding {
  const { decision, options, status } = event;
  if (status === 'expired') return { ending: 'expired', choice: null };
  if (!decision) return { ending: 'answered', choice: null };
  if (decision.option_id === ELSEWHERE) return { ending: 'byTerminal', choice: null };
  const choice = options.find((option) => option.id === decision.option_id) ?? null;
  if (decision.by === 'terminal') return { ending: 'byTerminal', choice };
  if (decision.by === 'policy') return { ending: 'byPolicy', choice };
  // An option the event does not list says nothing of what it did.
  if (!choice) return { ending: 'answered', choice: null };
  return { ending: PLAIN.get(idOf(choice)) ?? FURTHER.get(idOf(choice)) ?? 'chosen', choice };
}

/**
 * Whether the line has to name the option beside how it ended. "You allowed"
 * says it all for "Allow once", not for "Always allow", and never for a choice
 * made somewhere else.
 */
export function namesChoice({ ending, choice }: ApprovalEnding): boolean {
  if (choice === null) return false;
  return (ending !== 'allowed' && ending !== 'refused') || !PLAIN.has(idOf(choice));
}

const ORDER: Record<string, number> = { primary: 0, secondary: 1, danger: 2 };

/** The options as the card lays them out: the way to accept first, the way to refuse last. */
export function byStyle(options: readonly ApprovalOption[]): ApprovalOption[] {
  return [...options].sort((a, b) => (ORDER[a.style] ?? 1) - (ORDER[b.style] ?? 1));
}

export function questionEnding(event: QuestionEvent): Ending {
  if (event.status === 'expired') return 'expired';
  if (event.by === 'terminal') return 'byTerminal';
  return event.by === 'remote' ? 'answeredByMe' : 'answered';
}

export function endingWords(ending: Ending): string {
  switch (ending) {
    case 'allowed':
      return strings.approvals.allowed;
    case 'refused':
      return strings.approvals.refused;
    case 'chosen':
    case 'answeredByMe':
      return strings.approvals.answered;
    case 'answered':
      return strings.chat.questionResolved;
    case 'byTerminal':
      return strings.approvals.byTerminal;
    case 'byPolicy':
      return strings.approvals.byPolicy;
    case 'expired':
      return strings.approvals.expired;
  }
}

/** The options an answer picked. An answer given as words picked none. */
export function pickedOptions(question: QuestionSpec, answer: string[] | string | undefined): string[] {
  return Array.isArray(answer) ? answer.filter((id) => question.options.some((o) => o.id === id)) : [];
}

/**
 * The answer in words: the labels of what was picked, or what was typed. A
 * secret is never said again, as its field promised.
 */
export function answerWords(question: QuestionSpec, answer: string[] | string | undefined): string {
  if (question.secret || answer === undefined) return '';
  if (typeof answer === 'string') return answer;
  const label = (id: string): string => question.options.find((o) => o.id === id)?.label ?? id;
  return answer.map(label).join(strings.approvals.separator);
}
