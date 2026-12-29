/** Maps a rejected gateway request to a sentence the user can act on. */
import { strings, stringTables } from '../strings';
import { RequestError } from './ws';

/**
 * Read when the failure happens, never at import: a table captured at module
 * scope would keep speaking the language the app booted in.
 */
function byCode(code: string): string | undefined {
  const sentences: Record<string, string> = {
    not_found: strings.errors.notFound,
    device_offline: strings.errors.deviceOffline,
    disconnected: strings.errors.disconnected,
    conflict: strings.errors.conflictTerminal,
    timeout: strings.errors.timeout,
    unsupported: strings.errors.unsupported,
    too_large: strings.errors.tooLarge,
  };
  return sentences[code];
}

/**
 * The code decides the sentence. A locally minted failure carries no message at
 * all, so one the table has no sentence for — the connection went before the
 * answer came — falls through to the caller's own fallback rather than reaching
 * the screen as an empty line.
 */
export function errorText(error: unknown, fallback: string = strings.errors.generic): string {
  if (error instanceof RequestError) return byCode(error.code) || error.message || fallback;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

/**
 * A78: a message was not sent because its files did not all get to the computer. It says why itself,
 * unless the person took the message back, which `cancelled` tells.
 */
export class NotBrought extends Error {
  readonly cancelled: boolean;
  constructor(reason: string, cancelled = false) {
    super(reason);
    this.name = 'NotBrought';
    this.cancelled = cancelled;
  }
}

/**
 * Why a message came back, or null where the person took it back themselves while its files were on
 * their way (A78).
 */
export function sendRefusal(error: unknown): string | null {
  if (error instanceof NotBrought && error.cancelled) return null;
  return errorText(error, strings.composer.sendFailed);
}

/** Whether a sentence on screen is this one of the app's own, in whichever language it was said. */
const says = (sentence: string, failure: 'disconnected' | 'deviceOffline'): boolean =>
  Object.values(stringTables).some(({ errors }) => errors[failure] === sentence);

/**
 * That there is no connection is over as soon as there is one, so the sentence
 * goes by itself then, where every other failure waits to be read.
 */
export const saysNoConnection = (sentence: string): boolean => says(sentence, 'disconnected');

/** So does the one that a computer is offline, at the moment that computer is back. */
export const saysOffline = (sentence: string): boolean => says(sentence, 'deviceOffline');

/**
 * A40: what `session.set` and `session.command` say when they are refused.
 * A `conflict` from either is the device explaining why it could not reach the
 * session — the terminal it types into is running a turn, or somebody is
 * typing there — and only the device knows which. Its sentence is shown as it
 * arrived; the canned one, about taking the session over, would be wrong.
 * Every other code keeps the app's own words.
 */
export function refusalText(error: unknown, fallback: string): string {
  if (error instanceof RequestError && error.code === 'conflict' && error.message) {
    return error.message;
  }
  return errorText(error, fallback);
}

/**
 * What a refused `session.answer` says, or null for nothing. F1: `not_found` is
 * a question that ended before the answer reached it, answered in the terminal
 * or another app, and its card says how.
 */
export function answerRefusal(error: unknown): string | null {
  if (error instanceof RequestError && error.code === 'not_found') return null;
  return errorText(error, strings.errors.answerFailed);
}

/**
 * A43: what a refused `session.queue_remove` says. `not_found` means the device
 * delivered the message before the request reached it, for a Remove as for an
 * edit, so the sentence says that and never the bare code.
 */
export function queueRemoveText(error: unknown): string {
  if (error instanceof RequestError && error.code === 'not_found') {
    return strings.composer.alreadySent;
  }
  return errorText(error, strings.errors.queueRemoveFailed);
}
