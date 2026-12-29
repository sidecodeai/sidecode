import type { Ring } from './sessionRing';

/**
 * The Sessions page's filter by status: All states, Running, Waiting, Ended.
 *
 * It goes by the ring round the agent's mark (`sessionRing`), so what one picks
 * is what one sees, and every session is in exactly one of the three options
 * that narrow the list:
 *
 * - Running is the ring that turns: a turn is under way.
 * - Waiting is the amber one: there is a permission to give or a question to
 *   answer.
 * - Ended is every other session, with no ring, as all have on a device that is
 *   offline, or with the red one of a turn that failed.
 */
export type StatusFilter = 'all' | 'running' | 'waiting' | 'ended';

/** The options, in the order the menu lists them. */
export const STATUS_FILTERS: readonly StatusFilter[] = ['all', 'running', 'waiting', 'ended'];

/** Whether a session with this ring passes the filter. */
export function matchesStatus(filter: StatusFilter, ring: Ring): boolean {
  switch (filter) {
    case 'all':
      return true;
    case 'running':
      return ring === 'working';
    case 'waiting':
      return ring === 'waiting';
    case 'ended':
      return ring === 'none' || ring === 'failed';
  }
}
