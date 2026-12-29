/**
 * What of the protocol a question is asked with: the fields its answer turns on,
 * and the ids a strict decoder insists on. The rest would only be in the way of
 * whoever reads the case.
 */
import type { Session, SessionActivity } from '../../src/protocol/types';

export const sessionWith = (fields: Partial<Session>): Session =>
  ({ session_id: 's', device_id: 'd', ...fields }) as Session;

/** When it began orders nothing, so it is the same everywhere. */
export const activity = (kind: SessionActivity['kind'], more: Partial<SessionActivity> = {}): SessionActivity => ({
  kind,
  ...more,
  at: 1000,
});
