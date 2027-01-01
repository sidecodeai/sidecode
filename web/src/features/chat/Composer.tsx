/**
 * The composer of a conversation (`docs/DESIGN.md` § "The composer"): one bar of
 * glass with the field, what the agent runs with, the microphone and the round
 * button. What each of them does lives in a hook of its own; this puts them
 * together for one session.
 */
import { useCallback, useRef } from 'react';
import { ComposerBox } from '../../components/ComposerBox';
import { OpenPopoversContext, useOpenPopovers } from '../../components/openPopovers';
import { cx } from '../../lib/cx';
import { agentLabel, strings } from '../../strings';
import type {
  AgentInfo,
  Command,
  PolishContextItem,
  QuestionAnswers,
  QuestionEvent,
  QueuedMessage,
  Session,
} from '../../protocol/types';
import { draftOf as answerDraftOf, useAnswers } from '../../stores/answers';
import { takesAnyFile, useDevices } from '../../stores/devices';
import { draftOf, filesThatGo, useDrafts } from '../../stores/drafts';
import { showsPastInput } from '../../stores/inputHistory';
import { hasFilesOnTheWay, useOutbox } from '../../stores/outbox';
import { letIn } from '../../stores/returning';
import { sessionKey } from '../../stores/sessions';
import { SessionRenameDialog } from '../sessions/SessionRenameDialog';
import { VoiceMeter } from '../voice/VoiceMeter';
import { composeAnswer } from './answering';
import { attachHint } from './attach';
import { isRead } from './attachments';
import { commandQuery } from './commands';
import { ComposerActions } from './ComposerActions';
import { ComposerField } from './ComposerField';
import { ComposerFiles } from './ComposerFiles';
import { ComposerNotices } from './ComposerNotices';
import { ComposerPlus } from './ComposerPlus';
import {
  canStop,
  canTakeOver,
  cardWaits,
  composerPlaceholder,
  fieldName,
  inTurn,
  queuesCommands,
  queuesRefused,
  roundFace,
  takesFiles,
  waitsForReply,
} from './composerState';
import { DictationDialogs } from './DictationDialogs';
import { useFieldFit } from './fieldFit';
import { fillField } from './fillField';
import type { SessionOptions } from './sessionOptions';
import { SessionWords } from './SessionWords';
import { SlashPanel } from './SlashPanel';
import { EditingStrip } from './UpNext';
import { useAppCommands } from './useAppCommands';
import { useAttach } from './useAttach';
import { useCommandPanel } from './useCommandPanel';
import { useComposerErrors } from './useComposerErrors';
import { useComposerSend } from './useComposerSend';
import { useComposerVoice } from './useComposerVoice';
import { useImeGuard } from './useImeGuard';
import { useInputHistory } from './useInputHistory';
import { useLeaveField } from './useLeaveField';
import { usePastSessions } from './usePastSessions';
import { useSendGuard } from './usePressGuard';
import { useQueuedEdit, type Send } from './useQueuedEdit';
import { useReturns } from './useReturns';
import { useSuggestion } from './useSuggestion';
import './composer.css';

interface Props {
  session: Session;
  agent: AgentInfo | null;
  deviceOnline: boolean;
  queue: QueuedMessage[];
  /** A20: the question the session is waiting on, when there is one. */
  question: QuestionEvent | null;
  sttEnabled: boolean;
  /**
   * A57: whether the gateway's speech backend returns words while the audio is
   * still arriving. False makes every dictation a batch one; absent — a gateway
   * too old to say — keeps the live words.
   */
  sttStreaming?: boolean;
  /** A29: this gateway has a polish model, so the setting can take effect. */
  polishEnabled?: boolean;
  /**
   * A29: the conversation the polish model is given, read when a dictation ends
   * rather than on every render — the page owns the timeline, not the composer.
   */
  polishContext?: () => PolishContextItem[];
  /**
   * A27: the slash commands this session offers now. Empty for an agent
   * without capability `commands`, whose panel has the app's own alone (A82).
   */
  commands?: Command[];
  /** `queueTs` only for an edited queued message going back into the line (A43). */
  onSend: Send;
  onAnswer: (requestId: string, answers: QuestionAnswers) => Promise<void>;
  onSetOption: (patch: SessionOptions) => void;
  onRemoveQueued: (queuedId: string) => void;
  /**
   * A43: take a queued message out of the line so the field can edit it;
   * rejects with the device's refusal. Without it the list offers Remove alone.
   */
  onTakeQueued?: (queuedId: string) => Promise<void>;
  onTakeover: () => void;
  /** Stop was pressed and the turn has not ended yet. */
  stopping: boolean;
  /** Stop the turn that is running. */
  onStop: () => void;
  /** A27: `/` was typed, so the list is asked for again if it is stale. */
  onCommandsNeeded?: () => void;
  /** A27: run the command the first word names. */
  onRunCommand?: (name: string, argument?: string) => Promise<void>;
  /** A82: open the new-session page for another one where this one is. */
  onStartLike?: () => void;
  /** A81: go to another conversation of this computer. */
  onOpenSession?: (sessionId: string) => void;
}

const NO_COMMANDS: Command[] = [];

export function Composer({
  session,
  agent,
  deviceOnline,
  queue,
  question,
  sttEnabled,
  sttStreaming,
  polishEnabled = false,
  polishContext,
  commands = NO_COMMANDS,
  onSend,
  onAnswer,
  onSetOption,
  onRemoveQueued,
  onTakeQueued,
  onTakeover,
  stopping,
  onStop,
  onCommandsNeeded,
  onRunCommand,
  onStartLike,
  onOpenSession,
}: Props) {
  /**
   * `docs/DESIGN.md` § "The composer" — **A draft belongs to its session**. The
   * words and the files are the session's, not this component's, so opening
   * another conversation shows its own draft and can never send this one's.
   */
  const key = sessionKey(session.device_id, session.session_id);
  const draft = useDrafts(draftOf(key));
  const { text, attachments, editing } = draft;
  const wrong = useComposerErrors(key, draft.refused, deviceOnline);
  const attach = useAttach(key, useDevices(takesAnyFile(session.device_id)), wrong.add);
  const files = takesFiles(session, agent);
  const ime = useImeGuard(useCallback(() => letIn(key), [key]));
  const { hold: holdSend, takesPress } = useSendGuard();
  const box = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  /**
   * `docs/DESIGN.md` § "The composer" — **While dictation runs, the field
   * follows the words**. A dictated write has no caret to keep the newest line
   * on screen, so the write itself asks for the tail and the next measurement
   * of the field grants it. Typing never sets this: a caret keeps itself
   * visible.
   */
  const followTail = useRef(false);
  /** Up waits for an older page (`useInputHistory`). */
  const wantsOlder = useRef(false);

  // A20: what the card on screen already holds, so the draft completes it
  // rather than competing with it.
  const answerDraft = useAnswers(answerDraftOf(question?.request_id ?? ''));
  const device = useDevices((s) => s.devices.find(({ device_id: id }) => id === session.device_id)?.name);
  const inTerminal = session.control === 'terminal';
  // A7: the composer is gated on `control`, never on `state` — a mirrored
  // session reports `running` while the terminal drives the turn.
  const disabled = inTerminal || !deviceOnline;
  const queues = queuesCommands(agent);
  // A78: a message whose files are on their way has its turn before a command that is sent now, so that one waits
  // as it does while a turn runs.
  const hasTurnAhead = useOutbox(hasFilesOnTheWay(key)) && queues;
  const running = inTurn(session) || hasTurnAhead;

  // A20: while a question is pending the field is that question's free-text
  // answer, so nothing is sent and nothing is queued behind it. A43: a queued
  // message being edited keeps the field, and the question waits for it.
  const answering = question !== null && !disabled && editing === null;
  const answer = answering ? composeAnswer(question, answerDraft, text) : null;

  // A27: the field offers commands only while it holds words of its own: neither
  // while a question is waiting for it, nor while it holds an entry of the queue
  // (A43), whatever that becomes there (`useComposerSend`).
  const commandable = !answering && !disabled && editing === null;
  const own = useAppCommands({
    session,
    agent,
    deviceOnline,
    fieldRef: field,
    onStartLike,
    canLeave: onOpenSession !== undefined,
  });
  const offer = commandable ? { can: own.can, commands } : null;
  // A command that was sent before opens no list while it is only looked at.
  const showsPast = showsPastInput(draft);
  const complete = (completion: string): void => {
    useDrafts.getState().setText(key, completion);
    field.current?.focus();
  };
  const panel = useCommandPanel({ offer, text, onTake: complete, shut: showsPast });
  /** A menu of the row is open, over the place of what a slash opens (`SlashPanel`). */
  const [isCovered, countMenus] = useOpenPopovers();

  const voice = useComposerVoice({
    draftKey: key,
    enabled: sttEnabled && !inTerminal,
    mayBegin: deviceOnline,
    streaming: sttStreaming,
    polishEnabled,
    polishContext,
    whenComposed: ime.whenComposed,
    onWords: () => {
      followTail.current = true;
    },
    holdSend,
  });
  const { takeFieldBack, dropPolish, forget, soundAlone } = voice;

  // A43: a queued message taken back into the field, and put back again. The
  // field lets go of a dictation and of a polish note when it takes one.
  const {
    begin: editQueued,
    putBack,
    cancel: cancelEdit,
  } = useQueuedEdit({
    draftKey: key,
    editing,
    field,
    commands,
    onTake: onTakeQueued,
    onSend,
    onErrors: wrong.say,
    onBegin: () => {
      takeFieldBack();
      dropPolish();
    },
    onEnd: holdSend,
  });

  const leaveField = useLeaveField({ draftKey: key, draft, forget, holdSend, onErrors: wrong.say });
  const past = usePastSessions({
    session,
    offer,
    text,
    fieldRef: field,
    shut: showsPast,
    // The blank behind it is what the list opens for.
    onAsk: () => complete(`${text.trim()} `),
    onOpen: (sessionId) => {
      leaveField('words');
      onOpenSession?.(sessionId);
    },
    onFailed: (reason) => wrong.say([reason], draft.walk !== null),
  });

  const { send, sendAnswer } = useComposerSend({
    draft,
    disabled,
    running,
    queues,
    queuesRefused: queuesRefused(session, agent),
    commands,
    offer,
    runOwn: own.run,
    onResume: past.onSend,
    question,
    answer,
    forget,
    leaveField,
    putBack,
    onSend,
    onAnswer,
    onRunCommand,
    onErrors: wrong.say,
    onRefused: wrong.takeBack,
  });

  // A43: an edited message on its way back into the line. The field keeps its
  // words until the gateway answers, and holds still while it does.
  const returning = editing?.sending === true;
  // What is sent takes its files along. An answer has none, and a draft that waits behind a walk
  // keeps its own.
  const going = answering ? [] : filesThatGo(draft);
  const filesToCome = !going.every(isRead);
  /**
   * What the round button waits for, whoever is at work on the draft. Enter is
   * Send, so it waits as well: a keystroke that sent anyway would be the button
   * in another guise.
   */
  const waitingFor =
    voice.slot === 'working'
      ? voice.waitingFor
      : returning
        ? strings.chat.sending
        : filesToCome
          ? strings.compose.readingFiles
          : null;
  const stoppable = canStop(session, agent, deviceOnline);
  const drafted = text.trim().length > 0 || going.length > 0;
  const ready = answering ? answer !== null : drafted && !disabled;
  const face = roundFace({ drafted, ready, answering, stoppable, waiting: cardWaits(session) });

  /**
   * PROTOCOL-FROZEN §5: `auto` is "send now if idle; if running, steer or queue".
   * Forcing `queue` here would make the `steer` capability unreachable, and
   * `shared_steer` with it (A51).
   */
  const submit = () => {
    if (voice.slot !== 'send' || waitingFor !== null || !takesPress()) return;
    wantsOlder.current = false;
    if (answering) sendAnswer();
    else send('auto');
  };
  const interrupts = stoppable && !answering && ready && !voice.busy && waitingFor === null;
  const interrupt = () => {
    if (!takesPress()) return;
    wantsOlder.current = false;
    send('interrupt');
  };

  /** A43: Cancel ends what the field was doing with the edit, then puts it back. */
  const cancelQueuedEdit = () => {
    takeFieldBack();
    dropPolish();
    cancelEdit();
  };

  const onEdit = (next: string) => {
    takeFieldBack();
    // A29: an edit is the person taking the words back; the note goes, and an
    // answer still in flight is no longer wanted.
    dropPolish();
    // A27: the list is asked for again on the keystroke that opens the panel, so
    // it is current the moment it is on screen.
    if (commandable && commandQuery(next) !== null && (showsPast || commandQuery(text) === null)) {
      onCommandsNeeded?.();
    }
    useDrafts.getState().setText(key, next);
  };

  const suggestion = useSuggestion(
    session,
    waitsForReply({ session, deviceOnline, question, queue, draft, writing: voice.writing }),
  );
  const placeholder = soundAlone
    ? ''
    : composerPlaceholder({ session, agent, deviceOnline, answering, editing: editing !== null });
  const expanded = useFieldFit({
    boxRef: box,
    fieldRef: field,
    text,
    placeholder: suggestion ?? placeholder,
    followTailRef: followTail,
  });
  const history = useInputHistory({
    draftKey: key,
    fieldRef: field,
    walk: draft.walk,
    free: !disabled && editing === null && !voice.writing,
    isComposing: ime.isComposing,
    isSending: ime.isSending,
    // A29: other words in the field, as after an edit.
    onStep: dropPolish,
    holdSend,
    wantsOlderRef: wantsOlder,
  });
  useReturns({
    draftKey: key,
    fieldRef: field,
    text,
    free: !voice.writing,
    isComposing: ime.isComposing,
    holdSend,
  });

  return (
    <div className="composer-wrap">
      <div className="composer-bar">
        <SlashPanel
          panel={panel}
          past={past}
          isCovered={isCovered}
          agent={agentLabel(session.agent)}
          running={running}
          queues={queues}
        />
        <OpenPopoversContext value={countMenus}>
          <ComposerBox
            boxRef={box}
            className={cx('composer', voice.busy && 'dictating', soundAlone && 'sound-alone')}
            expanded={expanded && !soundAlone}
            above={
              <>
                <ComposerNotices
                  errors={wrong.errors}
                  onDismissErrors={() => wrong.say([])}
                  voice={voice}
                  hint={inTerminal && deviceOnline ? attachHint(agent, device) : null}
                />
                {editing ? <EditingStrip sending={returning} onCancel={cancelQueuedEdit} /> : null}
                <ComposerFiles
                  files={attachments}
                  onRemove={(index) => useDrafts.getState().removeAttachment(key, index)}
                />
              </>
            }
            leading={
              <ComposerPlus
                sessionKey={key}
                fieldRef={field}
                disabled={disabled || voice.busy || returning}
                onFiles={files ? attach : null}
                history={history}
                taken={disabled || editing !== null}
                writing={voice.writing}
              />
            }
            field={
              <ComposerField
                ref={field}
                label={fieldName(session)}
                text={text}
                placeholder={placeholder}
                disabled={disabled}
                readOnly={returning}
                ime={ime}
                list={isCovered ? undefined : past.isOpen ? past : panel}
                onHistoryKey={history.onKeyDown}
                suggestion={
                  suggestion === null
                    ? null
                    : { text: suggestion, onTake: () => fillField(field, () => onEdit(suggestion)) }
                }
                onReach={voice.reachForField}
                onEdit={onEdit}
                onFiles={files && !returning ? attach : null}
                onSubmit={submit}
              />
            }
            options={
              voice.busy ? (
                <VoiceMeter voice={voice.controller} />
              ) : (
                <SessionWords
                  pickersRef={own.pickersRef}
                  session={session}
                  agent={agent}
                  queue={queue}
                  canEditQueued={onTakeQueued !== undefined && !disabled && editing === null}
                  onRemoveQueued={onRemoveQueued}
                  onEditQueued={(item) => void editQueued(item)}
                  onSetOption={onSetOption}
                />
              )
            }
            trailing={
              canTakeOver(session, agent, deviceOnline) ? (
                <button type="button" className="composer-takeover glass-flat" onClick={onTakeover}>
                  {strings.compose.takeOver}
                </button>
              ) : (
                <ComposerActions
                  voice={voice}
                  canDictate={sttEnabled}
                  disabled={disabled}
                  face={face}
                  waitingFor={waitingFor}
                  onSubmit={submit}
                  turn={
                    stoppable
                      ? { onInterrupt: interrupts ? interrupt : null, stopping, onStop }
                      : null
                  }
                />
              )
            }
          />
        </OpenPopoversContext>
      </div>
      <DictationDialogs asks={voice.asks} />
      {own.renaming ? <SessionRenameDialog session={own.renaming} onClose={own.onRenamed} /> : null}
    </div>
  );
}
