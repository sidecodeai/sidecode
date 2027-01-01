/**
 * A85 — a line that is for the session's agent, read as its device reads it: one that names a command of
 * the agent's runs that, and every other is a message.
 */
import { refusalText, sendRefusal } from '../../lib/errors';
import { strings } from '../../strings';
import type { Command } from '../../protocol/types';
import { destinationOf, type Destination } from './commands';

/** Where the line goes. An agent knows nothing of the app's own commands (A82), so one of those is a message. */
export function lineGoes(text: string, commands: readonly Command[]): Destination {
  const to = destinationOf(text, { can: [], commands });
  return to.goes === 'device' ? to : { goes: 'message' };
}

/**
 * Why a command was refused, in the device's own words: it may have to type it into a terminal, and only it
 * knows what was in the way there (A40). Null where it was taken back before it left.
 */
export const commandRefusal = (err: unknown): string | null =>
  sendRefusal(err) === null ? null : refusalText(err, strings.commands.failed);

/** Why a line was refused. One that brings files is a message, whatever it says. */
export function lineRefusal(
  err: unknown,
  { text, attachments }: { text: string; attachments: readonly unknown[] },
  commands: readonly Command[],
): string | null {
  const isCommand = attachments.length === 0 && lineGoes(text, commands).goes === 'device';
  return isCommand ? commandRefusal(err) : sendRefusal(err);
}
