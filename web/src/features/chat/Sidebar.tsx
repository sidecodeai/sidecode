import { useId, useLayoutEffect, useRef, useState } from 'react';
import { Search, SquarePen } from 'lucide-react';
import { DiscButton } from '../../components/DiscButton';
import { EdgeFade } from '../../components/EdgeFade';
import { cx } from '../../lib/cx';
import type { Session } from '../../protocol/types';
import { countWaiting, selectSessionList, useSessions, type SessionKey } from '../../stores/sessions';
import { strings } from '../../strings';
import { AccountButton } from '../account-menu/AccountButton';
import { SessionRenameDialog } from '../sessions/SessionRenameDialog';
import { SessionSearch } from '../sessions/SessionSearch';
import { QuotaCapsule } from './QuotaCapsule';
import { SidebarList } from './SidebarList';
import { SidebarToggle } from './SidebarToggle';
import { useSidebarFold } from './useSidebarFold';
import './sidebar.css';

interface Props {
  /** The conversation beside the list, null on the page of a new one. */
  activeKey: SessionKey | null;
  /** The computer whose accounts the quota rings are about. */
  deviceId: string | null;
  onNewSession: () => void;
}

/**
 * The chat's first column (`docs/DESIGN.md` § "The chat sidebar"): the
 * sessions, scrolling under two bars of glass. The toggle, the quota and New
 * session are at the top, the search and the account at the foot. Folded by
 * hand it is a rail of the same discs, one under another. Whatever a state does
 * not draw is not in the page at all, so nothing hidden can take focus or be
 * read out, and the controls both states draw stay the same elements, focus
 * included.
 */
export function Sidebar({ activeKey, deviceId, onNewSession }: Props) {
  const [query, setQuery] = useState('');
  // A55: the session whose Rename dialog is open, kept here and not in a row so
  // that the dialog outlives a row that moves between lists.
  const [renaming, setRenaming] = useState<Session | null>(null);
  const waiting = useSessions((s) => countWaiting(selectSessionList(s.sessions)));
  const agent = useSessions((s) => (activeKey ? (s.sessions[activeKey]?.agent ?? null) : null));
  const { collapsed, moving, setCollapsed, aside, toggle } = useSidebarFold();
  const id = useId();
  const searchField = useRef<HTMLInputElement>(null);
  // The rail's Search opens the sidebar and puts the caret in the field once it
  // is drawn: after the fold has moved the focus it took away, and before paint.
  const searchAsked = useRef(false);

  useLayoutEffect(() => {
    if (collapsed || !searchAsked.current) return;
    searchAsked.current = false;
    searchField.current?.focus({ preventScroll: true });
  }, [collapsed]);

  const askSearch = (): void => {
    searchAsked.current = true;
    setCollapsed(false);
  };

  const side = collapsed ? 'right' : 'bottom';
  const fold = (
    <SidebarToggle
      key="fold"
      ref={toggle}
      collapsed={collapsed}
      waiting={waiting}
      controls={id}
      onToggle={() => setCollapsed(!collapsed)}
    />
  );
  const start = (
    <DiscButton key="start" label={strings.chat.newSession} side={side} onClick={onNewSession}>
      <SquarePen aria-hidden />
    </DiscButton>
  );
  const find = (
    <DiscButton key="find" label={strings.common.search} side={side} onClick={askSearch}>
      <Search aria-hidden />
    </DiscButton>
  );
  const quota = <QuotaCapsule key="quota" deviceId={deviceId} agent={agent} upright={collapsed} />;

  return (
    <aside
      ref={aside}
      id={id}
      className={cx('sidebar', collapsed && 'collapsed', moving && 'moving')}
    >
      <div className="sidebar-inner">
        <div className="sidebar-head">
          {collapsed ? [fold, start, find, quota] : [fold, quota, start]}
        </div>

        {collapsed ? null : (
          <>
            <SessionSearch
              ref={searchField}
              className="sidebar-search glass"
              label={strings.chat.searchPlaceholder}
              query={query}
              onQuery={setQuery}
            />
            <SidebarList activeKey={activeKey} query={query} onRename={setRenaming} />
            <EdgeFade edge="top" />
            <EdgeFade edge="bottom" />
          </>
        )}

        <footer className={cx('sidebar-foot', collapsed && 'glass')}>
          <AccountButton place={collapsed ? 'rail' : 'sidebar'} />
        </footer>
      </div>

      {renaming ? (
        <SessionRenameDialog session={renaming} onClose={() => setRenaming(null)} />
      ) : null}
    </aside>
  );
}
