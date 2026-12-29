/**
 * Starting a session that may carry its first message (`docs/DESIGN.md` § "The
 * new session page"), which is the page's draft.
 *
 * It runs outside the page, so a start goes on when the person looks elsewhere
 * meanwhile. `session.create` goes out once and is never repeated from here: a
 * second one would be a second session. Whatever goes wrong, the words and the
 * files stay in a draft, with the reason: the page's while there is no session,
 * the session's once there is one.
 */
import { errorText } from '../../../lib/errors';
import { RequestError } from '../../../lib/ws';
import type { CreateSessionParams } from '../../../protocol/frames';
import type { Session } from '../../../protocol/types';
import { useChat } from '../../../stores/chat';
import { draftOf, useDrafts } from '../../../stores/drafts';
import type { Sent } from '../../../stores/returned';
import { keyOf, useSessions } from '../../../stores/sessions';
import { NEW_SESSION, useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import { isRead, textTooLong } from '../../chat/attachments';
import { findStarted, knownSessions } from './findStarted';

/**
 * What the page holds for the agent, or null when it holds nothing: the session
 * then opens with nothing said. The page starts nothing while a file is still
 * being read and holds still during a start, so this is what the person sent.
 */
function firstMessage(): Sent | null {
  const { text, attachments } = draftOf(NEW_SESSION)(useDrafts.getState());
  const words = text.trim();
  const files = attachments.filter(isRead);
  return words.length > 0 || files.length > 0 ? { text: words, attachments: files } : null;
}

/** Says over the page's field why nothing was started. What the field holds stays. */
function say(reason: string): void {
  useDrafts.getState().refuse(NEW_SESSION, { text: '', attachments: [], reason });
}

/** Whether the first message may go out at all. One too long says so, and nothing is asked or started. */
export function canCarry(): boolean {
  if (!textTooLong(firstMessage()?.text ?? '')) return true;
  say(strings.composer.textTooLong);
  return false;
}

/**
 * No answer came: the time ran out, or the connection went while the request
 * was out, which the socket reports without a word. Every other failure is an
 * answer or a request that never left, and nothing was started.
 */
const unanswered = (err: unknown): boolean =>
  err instanceof RequestError &&
  (err.code === 'timeout' || (err.code === 'internal' && err.message === ''));

/**
 * Why nothing was started. The computer says it best, in a sentence of its own:
 * an agent that is not signed in, a folder that is not there. That it is
 * offline, or that there is no connection to ask it over, is said in the app's
 * words.
 */
function failure(err: unknown): string {
  if (err instanceof RequestError && err.code !== 'device_offline' && err.message) {
    return err.message;
  }
  return errorText(err, strings.start.failed);
}

/** Starts the session. Nothing happens while another start is out. */
export async function startSession(params: CreateSessionParams): Promise<void> {
  const run = useStart.getState().begin();
  if (run === null) return;
  /** False once a sign-out has emptied the tab, after which nothing here may write into it. */
  const wanted = (): boolean => useStart.getState().run === run;
  useDrafts.getState().forgetRefusal(NEW_SESSION);
  const known = knownSessions();

  await useSessions.getState().create(params).then(
    async (session) => {
      if (!wanted()) return;
      sendFirst(session);
      await arrive(session, wanted);
    },
    async (err: unknown) => {
      const silent = unanswered(err);
      const found = silent && wanted() ? await findStarted(params, known, wanted) : null;
      if (!wanted()) return;
      // The words change hands only in front of the person: whoever is elsewhere
      // by now finds them on the page, where they left them.
      if (found !== null && useStart.getState().leave !== null) {
        handOver(found);
        await arrive(found, wanted);
        return;
      }
      say(silent ? strings.start.unsure : failure(err));
      useStart.getState().end();
    },
  );
}

/**
 * The first message goes the way every message does, so the conversation shows it
 * at once and offers Retry when its delivery is uncertain. One that was refused
 * for sure is a draft again, in the session it was for.
 */
function sendFirst(session: Session): void {
  const message = firstMessage();
  if (message === null) return;
  const key = keyOf(session);
  const chat = useChat.getState();
  chat.open(session.device_id, session.session_id, { fresh: true });
  chat
    .send(key, {
      text: message.text,
      mode: 'auto',
      attachments: message.attachments.map(({ name, mime, data_base64 }) => ({
        name,
        mime,
        data_base64,
      })),
    })
    .catch((err: unknown) =>
      useDrafts.getState().refuse(key, {
        ...message,
        reason: errorText(err, strings.composer.sendFailed),
      }),
    );
}

/** A session that is probably the one asked for gets the words as a draft, for the person to send. */
function handOver(session: Session): void {
  const message = firstMessage();
  if (message === null) return;
  useDrafts.getState().refuse(keyOf(session), { ...message, reason: strings.start.notSent });
}

/**
 * On to the session. The page keeps what it shows until it has gone, so it never
 * stands there emptied; whoever is elsewhere by now stays where they are.
 */
async function arrive(session: Session, wanted: () => boolean): Promise<void> {
  await useStart.getState().leave?.(keyOf(session));
  if (!wanted()) return;
  useDrafts.getState().clear(NEW_SESSION);
  useStart.getState().forgetChoices();
  useStart.getState().end();
}
