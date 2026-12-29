import { useCallback, useId, useRef, useState } from 'react';
import { strings } from '../../strings';
import { AccountMenu, type AccountPlace } from './AccountMenu';
import { SignOutDialog } from './SignOutDialog';
import { useAccountSummary } from './useAccountSummary';
import './accountMenu.css';

/**
 * Who is signed in, as their initials, and the menu of what belongs to the
 * account. The same button stays mounted when the sidebar folds to its rail, so
 * focus and an open menu stay with it.
 */
export function AccountButton({ place }: { place: AccountPlace }) {
  const summary = useAccountSummary();
  const button = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const menuId = useId();

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) button.current?.focus({ preventScroll: true });
  }, []);

  return (
    <>
      <button
        ref={button}
        type="button"
        className="account-button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={strings.accountMenu.button(summary.name)}
        onClick={() => setOpen((was) => !was)}
      >
        <span className="avatar" aria-hidden>
          {summary.initials}
        </span>
      </button>
      {open ? (
        <AccountMenu
          id={menuId}
          anchor={button}
          place={place}
          summary={summary}
          onClose={close}
          onSignOut={() => setSigningOut(true)}
        />
      ) : null}
      <SignOutDialog open={signingOut} onClose={() => setSigningOut(false)} />
    </>
  );
}
