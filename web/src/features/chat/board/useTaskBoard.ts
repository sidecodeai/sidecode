import type { Session } from '../../../protocol/types';
import { useBoards, type BoardEntry } from '../../../stores/board';
import { useConnection } from '../../../stores/connection';
import { sessionKey } from '../../../stores/sessions';
import { keepsNoBoards, openCount } from './boardView';

export interface TaskBoard {
  /** The store's copy, or nothing while the gateway has not answered. */
  entry: BoardEntry | undefined;
  /** How many of its tasks are doing or to do. */
  open: number;
}

/**
 * A62 — a conversation's task board, or null on a gateway that keeps none. One the account has not
 * turned on is a board too: its panel says what it is for and offers to.
 */
export function useTaskBoard(session: Pick<Session, 'device_id' | 'session_id'>): TaskBoard | null {
  const offered = useConnection((s) => s.board?.enabled === true);
  const entry = useBoards((s) => s.boards[sessionKey(session.device_id, session.session_id)]);
  if (!offered || keepsNoBoards(entry?.status)) return null;
  return { entry, open: openCount(entry) };
}
