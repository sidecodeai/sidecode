import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { SquarePen } from 'lucide-react';
import { Button } from '../../components/Button';
import { Loading } from '../../components/Loading';
import type { Session } from '../../protocol/types';
import { useDevices } from '../../stores/devices';
import { useSessions } from '../../stores/sessions';
import { strings } from '../../strings';
import { SessionGroups } from './SessionGroups';
import { SessionRenameDialog } from './SessionRenameDialog';
import { SessionsToolbar } from './SessionsToolbar';
import { useEmptyWords } from './useEmptyWords';
import { useSessionGroups } from './useSessionGroups';
import './sessions.css';

/**
 * Every session of the account: the list the chat sidebar draws, with room for
 * a session's path and for Close on its row, under a search and three filters.
 */
export function SessionsPage() {
  const loaded = useSessions((s) => s.loaded);
  const load = useSessions((s) => s.load);
  const devicesLoaded = useDevices((s) => s.loaded);
  const loadDevices = useDevices((s) => s.load);
  const statusFilter = useSessions((s) => s.statusFilter);
  const [typed, setTyped] = useState('');
  const [deviceFilter, setDeviceFilter] = useState<string | null>(null);
  // A55: the session whose Rename dialog is open. It lives here and not in a
  // row, which a status change can move to another list and unmount.
  const [renaming, setRenaming] = useState<Session | null>(null);
  const navigate = useNavigate();

  // The list needs both, and asking is quicker than waiting for the socket.
  useEffect(() => {
    if (!loaded) void load().catch(() => undefined);
  }, [loaded, load]);
  useEffect(() => {
    if (!devicesLoaded) void loadDevices().catch(() => undefined);
  }, [devicesLoaded, loadDevices]);

  const query = typed.trim();
  const groups = useSessionGroups(query, { deviceFilter, statusFilter });
  const empty = useEmptyWords(query, { deviceFilter, statusFilter });

  return (
    <>
      <div className="page-head">
        <h1>{strings.sessions.title}</h1>
        <Button className="ink-glass" onClick={() => navigate('/sessions/new')}>
          <SquarePen size={15} aria-hidden />
          {strings.sessions.new}
        </Button>
      </div>

      <SessionsToolbar
        query={typed}
        onQuery={setTyped}
        deviceFilter={deviceFilter}
        onDeviceFilter={setDeviceFilter}
      />

      {groups.length > 0 ? (
        <div className="sessions-list">
          <SessionGroups groups={groups} full onRename={setRenaming} />
        </div>
      ) : empty ? (
        <div className="empty" role={empty.narrowed ? 'status' : undefined}>
          <strong>{empty.title}</strong>
          {empty.hint}
        </div>
      ) : (
        <Loading />
      )}

      {renaming ? (
        <SessionRenameDialog session={renaming} onClose={() => setRenaming(null)} />
      ) : null}
    </>
  );
}
