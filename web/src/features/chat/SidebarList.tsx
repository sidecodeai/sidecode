import { memo, useRef } from 'react';
import type { Session } from '../../protocol/types';
import type { SessionKey } from '../../stores/sessions';
import { strings } from '../../strings';
import { SessionGroups } from '../sessions/SessionGroups';
import { useEmptyWords } from '../sessions/useEmptyWords';
import { useSessionGroups } from '../sessions/useSessionGroups';
import { SidebarFilter } from './SidebarFilter';

interface Props {
  /** The conversation beside the list, null on the page of a new one. */
  activeKey: SessionKey | null;
  /** The sidebar's own search, as typed. */
  query: string;
  /** A55: opens the Rename dialog, which the sidebar owns. */
  onRename: (session: Session) => void;
}

/**
 * The sidebar's sessions. Of the Sessions page's filters the one by agent is
 * theirs too. The one by status is not: the conversation open beside this list
 * changes status under the reader's eyes, and a filtered list would drop its
 * row the moment it did. A memo, because the page around it draws again with
 * every piece of a reply that streams in.
 */
export const SidebarList = memo(function SidebarList({ activeKey, query, onRename }: Props) {
  const needle = query.trim();
  const groups = useSessionGroups(needle);
  const list = useRef<HTMLElement>(null);
  return (
    <nav className="sidebar-list scroll-thin" aria-label={strings.nav.sessions} ref={list}>
      <SidebarFilter list={list} />
      {groups.length === 0 ? (
        <NoRows query={needle} />
      ) : (
        <SessionGroups groups={groups} activeKey={activeKey} onRename={onRename} />
      )}
    </nav>
  );
});

/** Why the list is empty. Of what left nothing, the way back is in sight; a first session is not. */
function NoRows({ query }: { query: string }) {
  const words = useEmptyWords(query);
  if (!words) return null;
  if (words.narrowed) {
    return (
      <p className="sidebar-empty" role="status">
        {words.title}
      </p>
    );
  }
  return (
    <p className="sidebar-empty">
      <strong>{words.title}</strong>
      {words.hint}
    </p>
  );
}
