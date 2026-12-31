import { useCallback, useEffect, useMemo, useRef } from 'react';
import { useNavigate, useParams } from 'react-router';
import { LostWords } from '../../components/LostWords';
import { answerRefusal, errorText, queueRemoveText, refusalText } from '../../lib/errors';
import { rpc } from '../../lib/gateway';
import { strings } from '../../strings';
import { useChat } from '../../stores/chat';
import { commandsOf, useCommands } from '../../stores/commands';
import { useConnection } from '../../stores/connection';
import { useDevices } from '../../stores/devices';
import { useOutbox } from '../../stores/outbox';
import { sessionKey, useSessions } from '../../stores/sessions';
import { useStart } from '../../stores/start';
import { emptyTimeline, selectPendingQuestion } from '../../stores/timeline';
import type { SendMode } from '../../protocol/frames';
import type { Command, QuestionAnswers } from '../../protocol/types';
import { polishContext } from '../voice/polish';
import { lineRefusal } from './agentLine';
import { isAwaited } from './awaited';
import { useBoardRequests } from './board/useBoardRequests';
import { ChatFrame } from './ChatFrame';
import { ChatHeader } from './ChatHeader';
import { ChatNotices } from './ChatNotices';
import { Composer } from './Composer';
import { ShowsFiles } from './files/ShowsFiles';
import { ChatBack } from './header/ChatBack';
import { NoConversation } from './NoConversation';
import { Sidebar } from './Sidebar';
import { applyOptions, revertOptions, type SessionOptions } from './sessionOptions';
import { StatusLine } from './StatusLine';
import { Timeline } from './Timeline';
import { useActionError } from './useActionError';
import { useFrontConversation } from './useFrontConversation';
import { useHistoryRetry } from './useHistoryRetry';
import { useStopTurn } from './useStopTurn';
import type { AttachmentDraft } from './attachments';
import './frame.css';

/** Stable identity, so an unopened session does not rebuild the view each render. */
const NO_TIMELINE = emptyTimeline();

/** A27: what an agent without capability `commands` offers, once and for all. */
const EMPTY_COMMANDS: Command[] = [];

export function ChatPage() {
  const { deviceId = '', sessionId = '' } = useParams();
  const key = sessionKey(deviceId, sessionId);
  const navigate = useNavigate();

  const openChat = useChat((s) => s.open);
  const closeChat = useChat((s) => s.close);
  const chat = useChat((s) => s.sessions[key]);
  const sendMessage = useChat((s) => s.send);
  const retrySend = useChat((s) => s.retrySend);
  const dismissSend = useChat((s) => s.dismissSend);
  const approveRequest = useChat((s) => s.approve);
  const answerQuestion = useChat((s) => s.answer);
  const expandBlock = useChat((s) => s.expandBlock);
  const loadOlder = useChat((s) => s.loadOlder);
  const retryLoad = useChat((s) => s.retry);
  const removeQueued = useChat((s) => s.removeQueued);
  const runCommand = useChat((s) => s.runCommand);
  const commands = useCommands(commandsOf(sessionId));
  const session = useSessions((s) => s.sessions[key]);
  const listed = useSessions((s) => s.loaded);
  const takeoverSession = useSessions((s) => s.takeover);
  const devices = useDevices((s) => s.devices);
  const socketStatus = useConnection((s) => s.status);
  const stt = useConnection((s) => s.stt);
  const polish = useConnection((s) => s.polish);
  const pending = useOutbox((s) => s.pending);

  const device = useMemo(
    () => devices.find((d) => d.device_id === deviceId) ?? null,
    [devices, deviceId],
  );
  const online = device?.online ?? false;
  const agent = useMemo(
    () => device?.agents.find((a) => a.agent === session?.agent) ?? null,
    [device, session?.agent],
  );

  // Every request the timeline can issue reports its failure here rather than
  // rejecting into an unhandled promise. It is said in the conversation it was
  // asked for in, and nowhere else.
  const [actionError, setActionError] = useActionError(key);

  // The conversation this page last opened. A run of the effect below for
  // another one is the person opening it; one for the same is the socket
  // coming back, which keeps the copy and the reader's place (`docs/WEB.md`
  // § "Opening a conversation").
  const openedKey = useRef<string | null>(null);
  useEffect(() => {
    if (!deviceId || !sessionId) return;
    if (socketStatus !== 'open') return;
    const fresh = openedKey.current !== key;
    openedKey.current = key;
    openChat(deviceId, sessionId, { fresh });
    return () => closeChat(deviceId, sessionId);
  }, [deviceId, sessionId, key, socketStatus, openChat, closeChat]);

  // A47: an open conversation is a seen one only while the page is in front.
  const inFront = useFrontConversation(deviceId, sessionId);

  // A62: the task board is asked for once the subscribe answers, when the page
  // comes back in front, and when the account turns the board on.
  useBoardRequests(deviceId, sessionId, inFront);

  // A conversation that could not be read is asked for again by itself: when its
  // device comes online, and on a short backoff while it is.
  const unreadFor = chat?.error ?? null;
  useHistoryRetry(key, unreadFor !== null, online, retryLoad);

  // A27: the list is fetched when the conversation opens, so the panel is on
  // screen the moment `/` is typed. An agent without the capability is never
  // asked — the device would answer `unsupported`.
  const hasCommands = agent?.capabilities.includes('commands') ?? false;
  useEffect(() => {
    if (!sessionId || !hasCommands || socketStatus !== 'open') return;
    useCommands.getState().open(sessionId);
  }, [sessionId, hasCommands, socketStatus]);

  const onCommandsNeeded = useCallback(() => {
    if (!hasCommands) return;
    useCommands.getState().refresh(sessionId);
  }, [hasCommands, sessionId]);

  /**
   * A27: the refusal travels on to the composer, which reports it under the
   * field the way a failed send does, in the device's own words.
   */
  const onRunCommand = useCallback(
    async (name: string, argument?: string) => {
      setActionError(null);
      await runCommand(key, name, argument);
    },
    [runCommand, key, setActionError],
  );

  const unconfirmed = useMemo(
    () => Object.values(pending).filter((p) => p.sessionKey === key && p.error !== null),
    [pending, key],
  );

  const onRetryUnconfirmed = useCallback(() => {
    setActionError(null);
    for (const entry of unconfirmed) {
      retrySend(entry.id).catch((err: unknown) => setActionError(lineRefusal(err, entry, commands)));
    }
  }, [unconfirmed, commands, retrySend, setActionError]);

  const onDismissError = useCallback(() => setActionError(null), [setActionError]);

  const onDismissUnconfirmed = useCallback(() => {
    for (const { id } of unconfirmed) dismissSend(id);
  }, [unconfirmed, dismissSend]);

  // A20: the composer answers the question the timeline is waiting on.
  const timeline = chat?.timeline ?? NO_TIMELINE;
  const question = useMemo(() => selectPendingQuestion(timeline), [timeline]);

  // A29: the conversation a dictation is polished against, read at the moment
  // the dictation ends rather than held by the composer.
  const buildPolishContext = useCallback(() => polishContext(timeline), [timeline]);

  const onSend = useCallback(
    async (text: string, attachments: readonly AttachmentDraft[], mode: SendMode, queueTs?: number) => {
      await sendMessage(key, {
        text,
        mode,
        attachments,
        ...(queueTs === undefined ? {} : { queueTs }),
      });
    },
    [sendMessage, key],
  );

  /**
   * Every change the model card makes is drawn the moment it is made: the
   * lightning fills, the word changes, the model name switches, and the
   * device's reply confirms it. A refusal takes back what this change wrote and
   * nothing that arrived since (`revertOptions`).
   */
  const onSetOption = useCallback(
    (patch: SessionOptions) => {
      const store = useSessions.getState();
      const previous = store.sessions[key];
      if (!previous) return;
      /**
       * A40: a shared session has a terminal showing the same thing, and the
       * device may have to type the change into it. The card follows the
       * reply there — which comes once the terminal has taken it — rather
       * than running ahead of the screen beside it. Everywhere else the
       * change is drawn the moment it is made.
       */
      const ahead = previous.control !== 'shared';
      if (ahead) store.upsert(applyOptions(previous, patch));
      void rpc('session.set', { session_id: sessionId, ...patch })
        .then((result) => useSessions.getState().upsert(result.session))
        .catch((err: unknown) => {
          const { sessions, upsert } = useSessions.getState();
          const current = sessions[key];
          if (ahead && current) upsert(revertOptions(current, patch, previous));
          setActionError(refusalText(err, strings.errors.setFailed));
        });
    },
    [key, sessionId, setActionError],
  );

  const onTakeover = useCallback(() => {
    if (!session) return;
    void takeoverSession(session).catch((err: unknown) =>
      setActionError(errorText(err, strings.errors.takeoverFailed)),
    );
  }, [session, takeoverSession, setActionError]);

  const live = online && socketStatus === 'open';
  const { stopping, stop } = useStopTurn(key, session, live, setActionError);

  const onApprove = useCallback(
    async (requestId: string, optionId: string, message?: string) => {
      setActionError(null);
      try {
        await approveRequest(key, requestId, optionId, message);
      } catch (err) {
        setActionError(errorText(err, strings.errors.approveFailed), requestId);
      }
    },
    [approveRequest, key, setActionError],
  );

  /**
   * A20: the refusal travels on to the composer, which says why over the words
   * it hands back.
   */
  const onAnswer = useCallback(
    async (requestId: string, answers: QuestionAnswers) => {
      setActionError(null);
      await answerQuestion(key, requestId, answers);
    },
    [answerQuestion, key, setActionError],
  );

  /**
   * A card's Submit: on a refusal the card keeps what was chosen and the question
   * stays unanswered, and the banner says why.
   */
  const onCardAnswer = useCallback(
    async (requestId: string, answers: QuestionAnswers) => {
      try {
        await onAnswer(requestId, answers);
      } catch (err) {
        setActionError(answerRefusal(err), requestId);
        throw err;
      }
    },
    [onAnswer, setActionError],
  );

  const onOpenFull = useCallback(
    async (blockId: string) => {
      setActionError(null);
      try {
        await expandBlock(key, blockId);
      } catch (err) {
        setActionError(errorText(err, strings.errors.expandFailed));
      }
    },
    [expandBlock, key, setActionError],
  );

  // A43: a message the device sent before the Remove reached it is not an
  // error of ours, and the banner says what happened to it.
  const onRemoveQueued = useCallback(
    (queuedId: string) => {
      void removeQueued(key, queuedId).catch((err: unknown) =>
        setActionError(queueRemoveText(err)),
      );
    },
    [removeQueued, key, setActionError],
  );

  /**
   * A43: an edit takes the message out of the line before the field takes it.
   * The refusal travels on to the composer, which says under the field why
   * nothing opened — most often that the device had already sent it.
   */
  const onTakeQueued = useCallback(
    async (queuedId: string) => {
      setActionError(null);
      await removeQueued(key, queuedId);
    },
    [removeQueued, key, setActionError],
  );

  const onLoadOlder = useCallback(() => void loadOlder(key), [loadOlder, key]);
  const onRetryLoad = useCallback(() => retryLoad(key), [retryLoad, key]);

  /**
   * A35: both resume actions answer with the session, so the notice follows the
   * device rather than this app's guess. Change reports its own failure inside
   * the popover, so the rejection travels on.
   */
  const onResumeSet = useCallback(
    async (at: number) => {
      setActionError(null);
      const result = await rpc('session.resume_set', { session_id: sessionId, at });
      useSessions.getState().upsert(result.session);
    },
    [sessionId, setActionError],
  );

  const onResumeCancel = useCallback(() => {
    setActionError(null);
    void rpc('session.resume_cancel', { session_id: sessionId })
      .then((result) => useSessions.getState().upsert(result.session))
      .catch((err: unknown) => setActionError(errorText(err, strings.errors.resumeCancelFailed)));
  }, [sessionId, setActionError]);

  /** A new session starts on the computer of the one being read, where that is known. */
  const onNewSession = useCallback(
    () => navigate(device ? `/sessions/new?device=${encodeURIComponent(deviceId)}` : '/sessions/new'),
    [navigate, device, deviceId],
  );
  /** A82: `/new` and `/clear` go on in the same folder and with the same agent as well. */
  const onStartLike = useCallback(() => {
    if (session) useStart.getState().chooseLike(session);
    onNewSession();
  }, [session, onNewSession]);
  const onOpenSession = useCallback(
    (id: string) => navigate(`/sessions/${sessionKey(deviceId, id)}`),
    [navigate, deviceId],
  );

  // An address opened directly is ahead of the list of sessions, so that this one
  // is gone is said only once the list is there without it.
  if (!session) {
    return (
      <div className="chat-layout">
        <Sidebar activeKey={key} deviceId={deviceId} onNewSession={onNewSession} />
        {listed ? (
          <NoConversation />
        ) : (
          <ChatFrame
            awaited
            header={
              <header className="chat-header">
                <ChatBack />
              </header>
            }
          />
        )}
      </div>
    );
  }

  const awaited = isAwaited(chat);
  return (
    <div className="chat-layout">
      <Sidebar activeKey={key} deviceId={deviceId} onNewSession={onNewSession} />

      <ChatFrame
        awaited={awaited}
        header={
          // A55: keyed by conversation like the composer, so a Rename dialog open
          // on one is gone when the route moves to another. The transcript beside
          // it is keyed too, and siblings' keys differ.
          <ChatHeader
            key={`header/${key}`}
            session={session}
            agent={agent}
            device={device}
            todos={chat?.todos ?? []}
          />
        }
        notices={
          <ChatNotices
            resume={session.resume}
            onResumeSet={onResumeSet}
            onResumeCancel={onResumeCancel}
            error={actionError}
            onDismissError={onDismissError}
            unconfirmed={unconfirmed.length > 0}
            onRetryUnconfirmed={onRetryUnconfirmed}
            onDismissUnconfirmed={onDismissUnconfirmed}
          />
        }
        composer={
          // `docs/DESIGN.md` § "The composer" — **A draft belongs to its
          // session**. The route keeps one `ChatPage` across a switch, so the key
          // is what remounts the composer: a dictation running in the session
          // being left is handed to the job store (`useVoice` detaches on unmount)
          // and finishes into that session's draft, which `useDrafts` kept.
          <Composer
            key={key}
            session={session}
            agent={agent}
            deviceOnline={online}
            queue={chat?.queue ?? []}
            question={question}
            sttEnabled={stt.enabled}
            sttStreaming={stt.streaming}
            polishEnabled={polish.enabled}
            polishContext={buildPolishContext}
            commands={hasCommands ? commands : EMPTY_COMMANDS}
            onCommandsNeeded={onCommandsNeeded}
            onRunCommand={onRunCommand}
            onStartLike={onStartLike}
            onOpenSession={onOpenSession}
            onSend={onSend}
            onAnswer={onAnswer}
            onSetOption={onSetOption}
            onRemoveQueued={onRemoveQueued}
            onTakeQueued={onTakeQueued}
            onTakeover={onTakeover}
            stopping={stopping}
            onStop={stop}
          />
        }
      >
        {/* Keyed by conversation like the header and the composer, so
            the follow state, the scroll, the opening and the reading position
            start again with every conversation the route moves to. */}
        <ShowsFiles sessionId={sessionId} offered={device?.files === true}>
          <Timeline
            key={`timeline/${key}`}
            sessionKey={key}
            current={
              chat !== undefined && chat.subscription !== 'pending' && chat.historyLoaded
            }
            pagesAsked={chat?.pagesAsked ?? 0}
            timeline={awaited ? NO_TIMELINE : timeline}
            historyLoading={chat?.historyLoading ?? false}
            historyHasMore={chat?.historyHasMore ?? false}
            historyLoaded={chat?.historyLoaded ?? false}
            repairing={chat?.repairing ?? false}
            error={unreadFor}
            onRetry={onRetryLoad}
            onOpenFull={onOpenFull}
            onApprove={onApprove}
            onAnswer={onCardAnswer}
            onLoadOlder={onLoadOlder}
            footer={
              // It closes the rows, so it comes with the first of them. Where they
              // could not be read, that the device is offline is said already.
              awaited || (unreadFor !== null && !online) ? null : (
                <StatusLine
                  session={session}
                  deviceOnline={online}
                  timeline={timeline}
                />
              )
            }
          />
        </ShowsFiles>
      </ChatFrame>

      <LostWords className="sr-only" />
    </div>
  );
}
