import { ArrowLeft } from 'lucide-react';
import { Link } from 'react-router';
import { strings } from '../../../strings';
import '../../../components/discButton.css';
import './header.css';

/** The way back to the list of sessions, drawn only where no sidebar is one (`header.css`). */
export function ChatBack() {
  return (
    <Link
      to="/sessions"
      className="icon-btn disc-btn glass chat-back"
      aria-label={strings.nav.backToSessions}
    >
      <ArrowLeft aria-hidden />
    </Link>
  );
}
