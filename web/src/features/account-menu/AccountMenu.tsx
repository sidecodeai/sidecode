import { useEffect, useId, type KeyboardEvent, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router';
import { focusFirstItem, moveMenuFocus } from '../../components/menuKeys';
import type { Align, Side } from '../../components/popoverPlacement';
import { useAnchoredPanel } from '../../components/useAnchoredPanel';
import { strings } from '../../strings';
import type { AccountSummary } from './useAccountSummary';
import '../../components/popover.css';
import './accountMenu.css';

/**
 * Where the menu's button sits: the foot of the open chat sidebar, the foot of
 * its rail, or the top bar of every other page.
 */
export type AccountPlace = 'sidebar' | 'rail' | 'topbar';

/** Up from the sidebar's foot, over the sidebar; down and back from the top bar's trailing edge. */
const OPENS: Record<AccountPlace, { side: Side; align: Align }> = {
  sidebar: { side: 'top', align: 'end' },
  rail: { side: 'top', align: 'start' },
  topbar: { side: 'bottom', align: 'end' },
};

interface Props {
  /** The menu's id, which the button's `aria-controls` names. */
  id: string;
  /** The account button the menu belongs to. */
  anchor: RefObject<HTMLButtonElement | null>;
  place: AccountPlace;
  summary: AccountSummary;
  /** Closes the menu, with focus back on the button or left where a press put it. */
  onClose: (returnFocus: boolean) => void;
  onSignOut: () => void;
}

/**
 * The account menu, on the body beside its button: who is signed in and how;
 * beside a conversation, which has no top bar, Sessions and Devices; Settings;
 * Sign out last. A menu as the keyboard expects one (`menuKeys.ts`); Tab and
 * choosing an item close it with focus back on the button, as Escape does.
 */
export function AccountMenu({ id, anchor, place, summary, onClose, onSignOut }: Props) {
  const panel = useAnchoredPanel({ anchor, ...OPENS[place], onClose });
  const nameId = useId();
  const detailId = useId();

  useEffect(() => focusFirstItem(panel.current), [panel]);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>): void => {
    if (e.key !== 'Tab') {
      moveMenuFocus(e, panel.current);
      return;
    }
    // A menu is not a tab stop: leaving it closes it, back on the button.
    e.preventDefault();
    onClose(true);
  };

  const picked = (): void => onClose(true);

  return createPortal(
    <div className="popover-panel account-menu" data-place={place} ref={panel} onKeyDown={onKeyDown}>
      {/* The head names the menu, and is no item of it; each line is named
          apart, so the two are read as two words whatever the styles. */}
      <div className="account-menu-head">
        <span className="account-menu-name" id={nameId}>
          {summary.name}
        </span>
        <span className="account-menu-meta" id={detailId}>
          {summary.detail}
        </span>
      </div>
      <ul id={id} className="menu" role="menu" aria-labelledby={`${nameId} ${detailId}`}>
        {place === 'topbar' ? null : (
          <>
            <MenuLink to="/sessions" label={strings.nav.sessions} onPick={picked} />
            <MenuLink to="/devices" label={strings.nav.devices} onPick={picked} />
          </>
        )}
        <MenuLink to="/settings" label={strings.nav.settings} onPick={picked} />
        <li role="separator" className="account-menu-rule" />
        <li role="none">
          <button
            type="button"
            role="menuitem"
            className="menu-item danger-text"
            onClick={() => {
              // Focus is back on the button first, so the dialog hands it back there.
              onClose(true);
              onSignOut();
            }}
          >
            <span className="menu-label">{strings.settings.signOut}</span>
          </button>
        </li>
      </ul>
    </div>,
    document.body,
  );
}

interface MenuLinkProps {
  to: string;
  label: string;
  onPick: () => void;
}

function MenuLink({ to, label, onPick }: MenuLinkProps) {
  return (
    <li role="none">
      <Link role="menuitem" className="menu-item" to={to} onClick={onPick}>
        <span className="menu-label">{label}</span>
      </Link>
    </li>
  );
}
