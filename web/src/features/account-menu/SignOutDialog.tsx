import { useNavigate } from 'react-router';
import { ConfirmDialog } from '../../components/Modal';
import { strings } from '../../strings';
import { useAuth } from '../../stores/auth';

interface Props {
  open: boolean;
  onClose: () => void;
}

/**
 * Sign out, asked first: the gateway ends the session, then the login screen.
 * The account menu and the Settings Sign out row both open this one dialog, so
 * the two ask in the same words and do the same thing.
 */
export function SignOutDialog({ open, onClose }: Props) {
  const logout = useAuth((s) => s.logout);
  const navigate = useNavigate();
  return (
    <ConfirmDialog
      open={open}
      title={strings.settings.signOutConfirm}
      body={strings.settings.signOutNote}
      confirmLabel={strings.settings.signOut}
      danger
      onClose={onClose}
      onConfirm={async () => {
        await logout();
        navigate('/login', { replace: true });
      }}
    />
  );
}
