/**
 * One account in the Settings row's own type (settings.css): its name over what
 * it is and when it was last used, and its actions behind the "…".
 */
import { RowMenu } from '../../components/RowMenu';
import { cx } from '../../lib/cx';
import { relativeAgo } from '../../lib/format';
import type { UserRecord } from '../../protocol/types';
import { roleLabel, strings, userStateLabel } from '../../strings';

interface Props {
  user: UserRecord;
  /** `admin` is the operator: nothing of it can be changed here. */
  isOperator: boolean;
  onResetPassword: () => void;
  onToggleState: () => void;
  onDelete: () => void;
}

interface Action {
  label: string;
  act: () => void;
  danger?: boolean;
}

/** What the "…" offers. */
function actionsOf(props: Props): Action[] {
  const s = strings.users;
  const { user } = props;
  if (props.isOperator) return [];
  return [
    { label: s.resetPassword, act: props.onResetPassword },
    { label: user.state === 'disabled' ? s.enable : s.disable, act: props.onToggleState },
    { label: s.deleteAction, act: props.onDelete, danger: true },
  ];
}

export function UserRow(props: Props) {
  const { user } = props;
  const actions = actionsOf(props);
  const facts = [
    roleLabel(user.role),
    userStateLabel(user.state),
    strings.users.deviceCount(user.devices),
    user.last_login_at === null
      ? strings.users.neverSignedIn
      : strings.users.lastSignIn(relativeAgo(user.last_login_at)),
  ];

  return (
    <li className={cx('settings-row squircle account-row', user.state === 'disabled' && 'disabled')}>
      <div className="settings-row-text">
        <div className="settings-row-title account-name">{user.username}</div>
        <div className="settings-row-sentence facts">
          {facts.map((fact) => (
            <span key={fact}>{fact}</span>
          ))}
        </div>
      </div>

      {actions.length > 0 ? (
        <RowMenu>
          {(close) => (
            <ul className="menu" role="menu">
              {actions.map(({ label, act, danger }) => (
                <li key={label}>
                  <button
                    type="button"
                    role="menuitem"
                    className={cx('menu-item', danger && 'danger-text')}
                    onClick={() => {
                      close();
                      act();
                    }}
                  >
                    <span className="menu-label">{label}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </RowMenu>
      ) : null}
    </li>
  );
}
