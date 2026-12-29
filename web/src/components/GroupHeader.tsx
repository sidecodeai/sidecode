import type { ReactNode } from 'react';
import { ChevronRight, Laptop } from 'lucide-react';
import { cx } from '../lib/cx';
import { strings } from '../strings';
import './groupHeader.css';

interface GroupProps {
  expanded: boolean;
  onToggle: () => void;
  /**
   * While a search or a status is showing the group whatever the user folded,
   * a click would change nothing on screen and only flip the stored choice, so
   * the header takes none. It stays a button, marked inert for assistive
   * technology and drawn without the hover ink and the pointer.
   */
  locked?: boolean;
}

interface DeviceProps extends GroupProps {
  name: string;
  online: boolean;
}

/**
 * The header of one device's group. The Sessions page and the chat sidebar
 * share it so the two lists read the same way. The name is printed exactly as
 * the device reports it — never re-cased — and only a device that is offline
 * says how it is.
 */
export function DeviceGroupHeader({ name, online, ...group }: DeviceProps) {
  return (
    <GroupHead {...group} className="device-head">
      {/* The space parts the two for a screen reader; between flex items it is not drawn. */}
      <span className="device-head-name">{name}</span>{' '}
      <Laptop className="device-head-icon" aria-hidden />
      {online ? null : <span className="device-head-offline">{strings.list.offline}</span>}
    </GroupHead>
  );
}

/** One device's Archive, folded shut under its active rows. */
export function ArchiveGroupHeader({ count, ...group }: GroupProps & { count: number }) {
  return (
    <GroupHead {...group} className="archive-head">
      {strings.sessions.archiveGroup(count)}
    </GroupHead>
  );
}

function GroupHead({
  expanded,
  onToggle,
  locked = false,
  className,
  children,
}: GroupProps & { className: string; children: ReactNode }) {
  return (
    <button
      type="button"
      className={cx('group-head', className)}
      aria-expanded={expanded}
      aria-disabled={locked || undefined}
      onClick={locked ? undefined : onToggle}
    >
      {children}
      <ChevronRight className={cx('group-chevron', expanded && 'open')} aria-hidden />
    </button>
  );
}
