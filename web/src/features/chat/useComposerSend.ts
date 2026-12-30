/**
 * What the composer sends to the session's agent: a message, a slash command
 * (A27), a queued message put back into the line (A43), or the answer to the
 * question that waits for the field (A20).
 */
import { useCallback } from 'react';
import { answerRefusal, refusalText, sendRefusal } from '../../lib/errors';
import { strings } from '../../strings';
import type { SendMode } from '../../protocol/frames';
import type { QuestionAnswers, QuestionEvent } from '../../protocol/types';
import { useAnswers } from '../../stores/answers';
import type { Draft } from '../../stores/drafts';
import type { RefusedSend } from '../../stores/returned';
import { isRead, textTooLong, type AttachmentDraft } from './attachments';
import { destinationOf, type Destination, type Offer } from './commands';
import type { AppCommands } from './useAppCommands';
import type { LeaveField } from './useLeaveField';
import type { Send } from './useQueuedEdit';

interface Options {
  draft: Draft;
  /** Nothing can be sent: the terminal has the session, or its device is away. */
  disabled: boolean;
  /** A turn is under way. */
  running: boolean;
  /** What a first word may name now; null while the field is not a command's. */
  offer: Offer | null;
  /** Does what one of the app's own commands says (`useAppCommands`). */
  runOwn: AppCommands['run'];
  /** `/resume` was sent, whose words stay until a session has opened (`usePastSessions`). */
  onResume: () => void;
  /** A20: the question the session waits on, and what the draft makes of it. */
  question: QuestionEvent | null;
  answer: QuestionAnswers | null;
  /** The dictation and the polish behind the draft are done with once it goes. */
  forget: () => void;
  leaveField: LeaveField;
  putBack: (text: string, files: AttachmentDraft[], mode: 'queue' | 'interrupt') => void;
  onSend: Send;
  onAnswer: (requestId: string, answers: QuestionAnswers) => Promise<void>;
  onRunCommand: ((name: string, argument?: string) => Promise<void>) | undefined;
  /** The line that says what went wrong, or nothing. `overDraft`: the draft itself waits behind a walk. */
  onErrors: (messages: string[], overDraft: boolean) => void;
  /** A message, a command or an answer came back. The person may have left the page by then. */
  onRefused: (send: RefusedSend) => void;
}

export function useComposerSend({
  draft,
  disabled,
  running,
  offer,
  runOwn,
  onResume,
  question,
  answer,
  forget,
  leaveField,
  putBack,
  onSend,
  onAnswer,
  onRunCommand,
  onErrors,
  onRefused,
}: Options) {
  const { text, attachments, editing } = draft;
  const clearAnswer = useAnswers((s) => s.clear);
  const isWalking = draft.walk !== null;
  const say = useCallback((messages: string[]) => onErrors(messages, isWalking), [onErrors, isWalking]);

  /**
   * A20: submit the draft as the free-text answer of the first question with
   * no selection, alongside whatever the card holds. There is no optimistic
   * row: an answer is not a message, and the card resolving is the receipt.
   */
  const sendAnswer = useCallback(() => {
    if (!question || answer === null) return;
    const requestId = question.request_id;
    leaveField('words');
    onAnswer(requestId, answer)
      .then(() => clearAnswer(requestId))
      .catch((err: unknown) => onRefused({ text, attachments: [], reason: answerRefusal(err) }));
  }, [question, answer, text, onAnswer, clearAnswer, leaveField, onRefused]);

  /**
   * A12: the field is cleared and the message is put in the timeline in this
   * tick, before the request leaves. Only a refusal the gateway is certain
   * about comes back, and it hands the draft back.
   */
  const sendNow = useCallback(
    (mode: SendMode, value: string, files: AttachmentDraft[]) => {
      // A43: a queued message being edited goes back into the line, even
      // behind a steering agent, unless the menu interrupts with it.
      if (editing) {
        forget();
        putBack(value, files, mode === 'interrupt' ? 'interrupt' : 'queue');
        return;
      }
      leaveField('all');
      onSend(value, files, mode).catch((err: unknown) => {
        onRefused({ text: value, attachments: files, reason: sendRefusal(err) });
      });
    },
    [editing, onSend, forget, putBack, leaveField, onRefused],
  );

  /**
   * A27: a first word the session offers is a command, not a message. The
   * device refuses one mid-turn with `conflict`, so the composer says so
   * itself rather than spending a round trip on a refusal it can predict. One
   * the device answers itself runs at any time (A82).
   */
  const runDevice = useCallback(
    ({ command, argument }: Extract<Destination, { goes: 'device' }>, value: string) => {
      if (!onRunCommand) return;
      if (running && command.waitsForTurn) {
        forget();
        say([strings.commands.whileRunning]);
        return;
      }
      leaveField('words');
      onRunCommand(command.name, argument).catch((err: unknown) => {
        // A40: a command the device has to type reaches a busy terminal
        // sometimes, and only the device can say so.
        const reason = refusalText(err, strings.commands.failed);
        onRefused({ text: value, attachments: [], reason, command: true });
      });
    },
    [running, onRunCommand, forget, leaveField, say, onRefused],
  );

  /** A82: one of the app's own opens its control. Words it cannot use stay in the field, with why. */
  const runApp = useCallback(
    ({ does, argument }: Extract<Destination, { goes: 'app' }>, value: string) => {
      if (does === 'resume') {
        onResume();
        return;
      }
      const why = runOwn(does, argument, (reason) =>
        onRefused({ text: value, attachments: [], reason, command: true }),
      );
      if (why === null) {
        leaveField('words');
        return;
      }
      forget();
      say([why]);
    },
    [runOwn, onResume, forget, leaveField, say, onRefused],
  );

  /** A draft that can go goes. Never without a file that is still being read. */
  const send = useCallback(
    (mode: SendMode) => {
      const value = text.trim();
      if (disabled || (value.length === 0 && attachments.length === 0)) return;
      if (!attachments.every(isRead)) return;
      if (textTooLong(value)) {
        forget();
        say([strings.composer.textTooLong]);
        return;
      }
      const to = destinationOf(value, offer);
      if (to.goes === 'app') runApp(to, value);
      else if (to.goes === 'terminal') {
        forget();
        say([strings.compose.onlyInTerminal(to.name)]);
      } else if (to.goes === 'device') runDevice(to, value);
      else sendNow(mode, value, attachments);
    },
    [text, attachments, disabled, offer, forget, say, runApp, runDevice, sendNow],
  );

  return { send, sendAnswer };
}
