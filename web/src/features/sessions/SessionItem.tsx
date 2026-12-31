import { memo } from 'react';
import type { Device, Session } from '../../protocol/types';
import { useFront } from '../../stores/front';
import { showsUnseenDot, useSessions, type SessionKey } from '../../stores/sessions';
import { SessionLine } from './SessionLine';

interface Props {
  sessionKey: SessionKey;
  device: Device;
  /** The list's clock, so that every row reads the same one. */
  now: number;
  /** Whether it is the conversation beside the list. */
  selected: boolean;
  /** Whether the list has room for more on a row (`SessionLine`). */
  full: boolean;
  /** Which row of how many it is, where the list does not have them all (`SessionRows`). */
  place?: number;
  count?: number;
  onOpen: (session: Session) => void;
  /** A55: present only where the device can rename this session. */
  onRename?: (session: Session) => void;
}

/**
 * A row of a list. It reads its own session and nobody else's, so a turn that
 * runs draws one row again rather than the list. A memo, so that a change of
 * one session does not go through every row.
 */
export const SessionItem = memo(function SessionItem({ sessionKey, ...row }: Props) {
  const session = useSessions((s) => s.sessions[sessionKey]);
  // A47: the conversation in front of the person is being looked at, so its row
  // never shows the dot the `session.seen` on its way clears.
  const front = useFront((s) => (s.key === sessionKey ? s.key : null));
  if (!session) return null;
  return <SessionLine {...row} session={session} unseen={showsUnseenDot(session, front)} />;
});
