/**
 * What the composer's field says and what its round button does
 * (`docs/DESIGN.md` § "The composer"), read from the session, its device and the
 * draft alone. Nothing here draws, so every pair of them can be checked without
 * a render.
 */
import { agentLabel, strings } from '../../strings';
import type { AgentInfo, QuestionEvent, QueuedMessage, Session, SharedSettingKey } from '../../protocol/types';
import type { Draft } from '../../stores/drafts';
import { canAttachShared, canInterruptShared, canSetShared, canSteer, isTyped } from './attach';

/** The turn waits for the person, on a card in the transcript. */
export const cardWaits = ({ state }: Pick<Session, 'state'>): boolean =>
  state === 'needs_approval' || state === 'needs_input';

/** A turn is under way, one that waits for the person included. */
export const inTurn = (session: Pick<Session, 'state'>): boolean =>
  session.state === 'running' || session.state === 'starting' || cardWaits(session);

/**
 * Whether the device can end the turn that is under way, which it cannot while it
 * is offline. A7: a turn the terminal drives also reports `running`, but only the
 * terminal can stop it, so it has to be taken over first. A10: an attached session
 * can be stopped only when the device says the attachment carries an interrupt.
 */
export function canStop(
  session: Session,
  agent: AgentInfo | null,
  deviceOnline: boolean,
): boolean {
  if (!deviceOnline || !inTurn(session) || session.control === 'terminal') return false;
  return session.control !== 'shared' || canInterruptShared(agent);
}

/** A terminal has the session, and the device is there and able to take it over. */
export const canTakeOver = (
  session: Session,
  agent: AgentInfo | null,
  deviceOnline: boolean,
): boolean =>
  deviceOnline &&
  session.control === 'terminal' &&
  (agent?.capabilities.includes('takeover') ?? false);

/**
 * A17/A40: whether one setting is the device's to change. It is asked one setting
 * at a time: an attached Claude takes a typed `/model` and `/effort` and leaves the
 * permission mode where the terminal put it.
 */
export function canSetOption(
  session: Session,
  agent: AgentInfo | null,
  setting: SharedSettingKey,
): boolean {
  if (session.control === 'terminal') return false;
  return session.control !== 'shared' || canSetShared(agent, setting);
}

/** A11: whether files reach the agent. Where they cannot, nothing offers them. */
export const takesFiles = (session: Session, agent: AgentInfo | null): boolean =>
  session.control !== 'shared' || canAttachShared(agent);

/** A85: whether a command sent while a turn runs waits for its end. Else the device refuses it then. */
export const queuesCommands = (agent: AgentInfo | null): boolean =>
  agent?.capabilities.includes('queue_commands') ?? false;

/**
 * A85: whether a command that is refused with `conflict` goes into the queue instead, as nothing of it has run.
 * One that is typed into a terminal can have run all the same, and the reason is for whoever sits there.
 */
export const queuesRefused = (session: Session, agent: AgentInfo | null): boolean =>
  queuesCommands(agent) && !isTyped(session, agent);

interface PlaceholderInput {
  session: Session;
  agent: AgentInfo | null;
  deviceOnline: boolean;
  /** A20: a question waits for this field. */
  answering: boolean;
  /** A43: the field holds a queued message, which goes back into the line. */
  editing: boolean;
}

/** What a screen reader calls the field at any time: what it says while nothing runs. */
export const fieldName = ({ agent }: Pick<Session, 'agent'>): string =>
  strings.compose.ask(agentLabel(agent));

/** What the empty field says: whose turn it is, and what becomes of words typed now. */
export function composerPlaceholder({
  session,
  agent,
  deviceOnline,
  answering,
  editing,
}: PlaceholderInput): string {
  const s = strings.compose;
  if (!deviceOnline) return s.offline;
  if (session.control === 'terminal') return s.terminal;
  if (answering) return s.answer;
  if (!inTurn(session)) return fieldName(session);
  if (editing) return s.queue;
  if (session.state === 'needs_approval') return s.afterApproval;
  return canSteer(agent, session) ? s.steer : s.queue;
}

interface WaitInput {
  session: Session;
  deviceOnline: boolean;
  question: QuestionEvent | null;
  queue: readonly QueuedMessage[];
  draft: Pick<Draft, 'text' | 'attachments' | 'editing'>;
  /** Words of a dictation are still to come. */
  writing: boolean;
}

/**
 * A83: the conversation waits for a message, which the person may write here, and the field holds
 * nothing yet: no word, no file, no queued message and no dictation. Only then does it show a reply
 * the gateway suggested.
 */
export const waitsForReply = ({ session, deviceOnline, question, queue, draft, writing }: WaitInput): boolean =>
  deviceOnline &&
  session.control !== 'terminal' &&
  session.state === 'idle' &&
  question === null &&
  queue.length === 0 &&
  draft.text === '' &&
  draft.attachments.length === 0 &&
  draft.editing === null &&
  !writing;

export interface RoundFace {
  /** `start` is the first message's of a session that does not exist yet. */
  action: 'send' | 'answer' | 'start' | 'stop';
  tone: 'ink' | 'quiet';
  disabled: boolean;
}

interface RoundInput {
  /** The field or the files hold something to send. */
  drafted: boolean;
  /** What is held can go now. */
  ready: boolean;
  answering: boolean;
  /** `canStop`. */
  stoppable: boolean;
  /** `cardWaits`. */
  waiting: boolean;
}

/**
 * The round button's one rule. Something to send makes it Send, or Answer while
 * a question waits for the field; with nothing to send it stops the turn that is
 * under way; with neither it is Send at rest. While a card waits the card is what
 * the page is about, so Stop steps back beside it.
 */
export function roundFace({ drafted, ready, answering, stoppable, waiting }: RoundInput): RoundFace {
  const action = answering ? 'answer' : 'send';
  if (drafted) return { action, tone: 'ink', disabled: !ready };
  if (stoppable) return { action: 'stop', tone: waiting ? 'quiet' : 'ink', disabled: false };
  return { action, tone: 'quiet', disabled: true };
}
