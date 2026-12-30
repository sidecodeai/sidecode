/**
 * A62 — the account's task board, behind how the app reads: turning it off
 * deletes every board. A gateway too old to keep boards draws no row.
 */
import { strings } from '../../strings';
import { useConnection } from '../../stores/connection';
import { BoardConsent } from '../chat/board/BoardConsent';
import { useProviderNames } from '../consent/providerNames';
import { AccountPermissionRow } from './AccountPermissionRow';

export function TaskBoardRow() {
  const board = useConnection((s) => s.board);
  const name = useProviderNames().board;
  if (board === null) return null;
  const s = strings.settings;
  return (
    <AccountPermissionRow
      permission="task_board"
      title={s.taskBoard}
      note={s.taskBoardNote(name)}
      enabled={board.enabled}
      unsupported={s.taskBoardUnsupported}
      Consent={BoardConsent}
    />
  );
}
