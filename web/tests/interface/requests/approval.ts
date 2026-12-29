/** A request for approval as a question: what is asked for, who asks, and the folder the session is in. */
import type { ApprovalEvent } from '../../../src/protocol/types';
import { approval, numbered } from '../events';
import type { Asker } from './drawnCard';

export interface Question extends Asker {
  readonly name: string;
  readonly event: ApprovalEvent;
}

/** What an event has besides its ids. It asks about a command unless its kind says otherwise. */
export type Fields = Partial<ApprovalEvent>;

export const asks = (name: string, fields: Fields, asker: Partial<Asker> = {}): Question => ({
  name,
  event: numbered(approval('b', fields))[0] as ApprovalEvent,
  who: 'Claude Code',
  ...asker,
});

/** What a tool was given, its fields in the order the README asks for. */
export const inOrder = (input: Record<string, unknown>): Record<string, unknown> =>
  Object.fromEntries(Object.entries(input).sort(([a], [b]) => (a < b ? -1 : 1)));
