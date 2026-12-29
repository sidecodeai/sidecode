import type { Session } from '../protocol/types';

/** What the ring around an agent's mark says about its session. */
export type Ring = 'none' | 'working' | 'waiting' | 'failed';

/**
 * The ring of a session's row. An offline device says nothing about what it
 * last reported, so its sessions have none. A turn that failed keeps its red
 * ring while the session rests, until the next turn; a session that was closed
 * has nothing left to say.
 */
export function sessionRing(session: Pick<Session, 'state' | 'activity'>, online: boolean): Ring {
  if (!online) return 'none';
  switch (session.state) {
    case 'starting':
    case 'running':
      return 'working';
    case 'needs_approval':
    case 'needs_input':
      return 'waiting';
    case 'error':
      return 'failed';
    case 'idle':
    case 'readonly':
      return session.activity?.kind === 'failed' ? 'failed' : 'none';
    // `stopped`, and a state this build has never heard of.
    default:
      return 'none';
  }
}
