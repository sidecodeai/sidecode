import { useCallback } from 'react';
import { useNavigate } from 'react-router';
import { ArchiveGroupHeader, DeviceGroupHeader } from '../../components/GroupHeader';
import { useNow } from '../../lib/useNow';
import type { Session } from '../../protocol/types';
import { keyOf, type DeviceGroup, type SessionKey } from '../../stores/sessions';
import { useSettings } from '../../stores/settings';
import { SessionRows } from './SessionRows';

interface Props {
  groups: DeviceGroup[];
  /** The conversation beside the list, where there is one. */
  activeKey?: SessionKey | null;
  /** Whether the list has room for all a row can hold (`SessionItem`). */
  full?: boolean;
  /** A55: opens the Rename dialog, which outlives a row that moves between lists. */
  onRename: (session: Session) => void;
}

/**
 * Sessions by device, with each device's Archive folded under it: what the chat
 * sidebar scrolls and what the Sessions page is.
 */
export function SessionGroups({ groups, activeKey = null, full = false, onRename }: Props) {
  const toggleDeviceCollapsed = useSettings((s) => s.toggleDeviceCollapsed);
  const toggleArchiveExpanded = useSettings((s) => s.toggleArchiveExpanded);
  const now = useNow(60_000);
  const navigate = useNavigate();
  const open = useCallback((session: Session) => navigate(`/sessions/${keyOf(session)}`), [navigate]);
  const rows = { now, activeKey, full, onOpen: open, onRename };

  return groups.map(({ device, collapsed, active, archive, archiveExpanded, revealing }) => (
    <section className="session-group" key={device.device_id}>
      <DeviceGroupHeader
        name={device.name}
        online={device.online}
        expanded={!collapsed}
        onToggle={() => toggleDeviceCollapsed(device.device_id)}
        locked={revealing}
      />
      {!collapsed && active.length > 0 ? (
        <SessionRows sessions={active} device={device} {...rows} />
      ) : null}
      {!collapsed && archive.length > 0 ? (
        <>
          <ArchiveGroupHeader
            count={archive.length}
            expanded={archiveExpanded}
            onToggle={() => toggleArchiveExpanded(device.device_id)}
            locked={revealing}
          />
          {archiveExpanded ? <SessionRows sessions={archive} device={device} {...rows} /> : null}
        </>
      ) : null}
    </section>
  ));
}
