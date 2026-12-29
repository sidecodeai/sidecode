import { useNavigate } from 'react-router';
import { strings } from '../../strings';

/** The column of a conversation that is gone: that it is, and the way out. */
export function NoConversation() {
  const navigate = useNavigate();
  return (
    <div className="chat-main">
      <div className="empty chat-missing">
        <strong>{strings.errors.sessionMissing}</strong>
        <button type="button" className="btn small" onClick={() => navigate('/sessions')}>
          {strings.nav.backToSessions}
        </button>
      </div>
    </div>
  );
}
