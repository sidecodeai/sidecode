/**
 * What the composer sends to the session's agent: a message, a slash command
 * (A27) that runs now or waits its turn among the messages (A85), an entry of the
 * queue put back into the line (A43), or the answer to the question that waits
 * for the field (A20).
 */
import { useCallback } from 'react';
import { answerRefusal, sendRefusal } from '../../lib/errors';
import { RequestError } from '../../lib/ws';
import { strings } from '../../strings';
import type { SendMode } from '../../protocol/frames';
import type { Command, QuestionAnswers, QuestionEvent } from '../../protocol/types';
import { useAnswers } from '../../stores/answers';
import { filesThatGo, type Draft } from '../../stores/drafts';
import type { RefusedSend, Sent } from '../../stores/returned';
import { commandRefusal, lineGoes } from './agentLine';
import { isRead, textTooLong } from './attachments';
import { commandSend, destinationOf, type Destination, type Offer } from './commands';
import type { AppCommands } from './useAppCommands';
import type { LeaveField } from './useLeaveField';
import type { PutBack, Send } from './useQueuedEdit';

interface Options {
  draft: Draft;
  /** Nothing can be sent: the terminal has the session, or its device is away. */
  disabled: boolean;
  /** A turn is under way. */
  running: boolean;
  /** A85: the device holds a command until the turn ends (`queuesCommands`). */
  queues: boolean;
  /** It does so with one that it has refused for a turn, too (`queuesRefused`). */
  queuesRefused: boolean;
  /** What the session's agent offers now. */
  commands: readonly Command[];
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
  putBack: (entry: PutBack) => void;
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
  queues,
  queuesRefused,
  commands,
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
  const { text, editing } = draft;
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
   * A12: the field is cleared and what was in it is put in the timeline in this
   * tick, before the request leaves. Only a refusal the gateway is certain about
   * comes back, and it hands back what left. A command takes no files along. A43:
   * an edited entry of the queue stays in the field until the request took it.
   */
  const dispatch = useCallback(
    (sent: Sent, by: (queueTs?: number) => Promise<void>, reasonOf: PutBack['reasonOf']) => {
      if (editing) {
        forget();
        putBack({ by, reasonOf, leavesFiles: sent.command === true });
        return;
      }
      leaveField(sent.command ? 'words' : 'all');
      by().catch((err: unknown) => onRefused({ ...sent, reason: reasonOf(err) }));
    },
    [editing, forget, putBack, leaveField, onRefused],
  );

  /**
   * `session.send`. An edited entry goes back into its place in the line, even
   * behind a steering agent, unless the menu interrupts with it, which has no
   * place to keep.
   */
  const sendNow = useCallback(
    (mode: SendMode, sent: Sent) => {
      const { text: words, attachments: files } = sent;
      dispatch(
        sent,
        (queueTs) =>
          queueTs === undefined || mode === 'interrupt'
            ? onSend(words, files, mode)
            : onSend(words, files, 'queue', queueTs),
        sent.command ? commandRefusal : sendRefusal,
      );
    },
    [dispatch, onSend],
  );

  /**
   * A85: a turn can begin before the page hears of it. The device refuses the command for it, and the line goes
   * into the queue after all, as one that is sent while the turn is shown. It is sent for that once.
   */
  const runOrQueue = useCallback(
    async (line: string, run: () => Promise<void>) => {
      try {
        await run();
      } catch (err) {
        if (!queuesRefused || !(err instanceof RequestError && err.code === 'conflict')) throw err;
        await onSend(line, [], 'queue');
      }
    },
    [queuesRefused, onSend],
  );

  /**
   * A27: a first word the session offers is a command, not a message. While a
   * turn runs it waits in the queue as the line it is (A85). A device that cannot
   * hold it refuses it then, so the composer says so itself rather than spending
   * a round trip on that.
   */
  const runDevice = useCallback(
    (mode: SendMode, value: string, { command, argument }: Extract<Destination, { goes: 'device' }>) => {
      const how = commandSend(command, {
        running,
        queues,
        editing: editing !== null,
        interrupts: mode === 'interrupt',
      });
      const line: Sent = { text: value, attachments: [], command: true };
      if (how === 'refused') {
        forget();
        say([strings.commands.whileRunning]);
      } else if (how !== 'now') {
        sendNow(how, line);
      } else if (onRunCommand) {
        const run = () => onRunCommand(command.name, argument);
        dispatch(line, () => runOrQueue(value, run), commandRefusal);
      }
    },
    [running, queues, editing, onRunCommand, forget, say, dispatch, runOrQueue, sendNow],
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

  /** A draft that can go goes. Never without a file of its own that is still being read. */
  const send = useCallback(
    (mode: SendMode) => {
      const value = text.trim();
      const attachments = filesThatGo(draft);
      if (disabled || (value.length === 0 && attachments.length === 0)) return;
      if (!attachments.every(isRead)) return;
      if (textTooLong(value)) {
        forget();
        say([strings.composer.textTooLong]);
        return;
      }
      // A43: an entry of the queue is for the agent, whatever it has become.
      const to = editing ? lineGoes(value, commands) : destinationOf(value, offer);
      if (to.goes === 'app') runApp(to, value);
      else if (to.goes === 'terminal') {
        forget();
        say([strings.compose.onlyInTerminal(to.name)]);
      } else if (to.goes === 'device') runDevice(mode, value, to);
      else sendNow(mode, { text: value, attachments });
    },
    [draft, text, editing, disabled, commands, offer, forget, say, runApp, runDevice, sendNow],
  );

  return { send, sendAnswer };
}
