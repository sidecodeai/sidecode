/** Why an agent asks, in its own words (A73). */
import type { ApprovalEvent } from '../../../protocol/types';
import type { AskKind } from './askKind';
import { firstText, type Given } from './toolInput';

/** The fields agents write those words in. */
export const REASON_FIELDS: readonly string[] = ['reason', 'description'];

/** As long as a device makes a reason. */
const LONGEST = 200;

/** What Claude Code writes of a command the model had no words for. */
const UNDESCRIBED = 'Run shell command';

/**
 * A device from before A73 sends the words nowhere but in the input: Codex's
 * reason, and what an agent describes a command with. In any other request a
 * description is of something else, and a tool nobody here knows may be given
 * either as an argument.
 */
export function reasonOf(event: ApprovalEvent, kind: AskKind, given: Given, command: string | null): string | null {
  if (event.reason) return event.reason;
  if (kind === 'tool') return null;
  const fields = kind === 'shell' ? REASON_FIELDS : ['reason'];
  const line = oneLine(firstText({ ...given.around, ...given.input }, fields));
  if (addsNothing(line, null, command)) return null;
  return line.length > LONGEST ? `${line.slice(0, LONGEST - 1).trimEnd()}…` : line;
}

/** Whether an agent's words about its request say no more than the card does. */
export function addsNothing(words: unknown, reason: string | null, command: string | null): boolean {
  const line = oneLine(words);
  return line === '' || line === UNDESCRIBED || line === reason || line === oneLine(command);
}

const oneLine = (words: unknown): string =>
  typeof words === 'string' ? words.trim().replace(/\s+/g, ' ') : '';
