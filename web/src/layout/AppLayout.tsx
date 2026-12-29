import { NavLink, Outlet } from 'react-router';
import { EdgeFade } from '../components/EdgeFade';
import { AccountButton } from '../features/account-menu/AccountButton';
import { LiveEntry } from '../features/live/LiveEntry';
import { cx } from '../lib/cx';
import { strings } from '../strings';
import { useConnection } from '../stores/connection';
import { Mark } from './Mark';
import './layout.css';

/** Built on every render, so the tabs follow the interface language. */
function tabs(): { to: string; label: string }[] {
  return [
    { to: '/devices', label: strings.nav.devices },
    { to: '/sessions', label: strings.nav.sessions },
    { to: '/settings', label: strings.nav.settings },
  ];
}

/** Every page but a conversation and a terminal: the bar that floats over it, and the page. */
export function AppLayout() {
  const status = useConnection((s) => s.status);

  return (
    <div className="shell">
      <header className="topbar">
        <EdgeFade edge="top" />
        <div className="brand">
          <Mark size={24} />
          <span>{strings.productName}</span>
        </div>
        <nav className="tabs glass" aria-label={strings.nav.primary}>
          {tabs().map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              className={({ isActive }) => cx('tab', isActive && 'active')}
            >
              <span className="tab-label">{tab.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="topbar-right">
          <div className="topbar-assistant glass">
            <LiveEntry />
          </div>
          {status !== 'open' ? (
            <span className="conn-chip" title={strings.connection.reconnecting}>
              <span className="spinner" aria-hidden />
              <span className="sr-only">{strings.connection.reconnecting}</span>
            </span>
          ) : null}
          <AccountButton place="topbar" />
        </div>
      </header>
      <main className="page scroll-thin">
        <Outlet />
      </main>
    </div>
  );
}
