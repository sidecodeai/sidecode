import { AgentDisc } from '../../../components/AgentDisc';
import { sessionRing } from '../../../components/sessionRing';
import { baseName, tildePath } from '../../../lib/format';
import type { Session } from '../../../protocol/types';
import { agentLabel, sessionTitle, strings } from '../../../strings';

interface Props {
  session: Session;
  /** Its computer is online: one that is not says nothing of what the agent is doing. */
  online: boolean;
  /** Absent while the device cannot rename the session (A55), whose title is then no button. */
  onRename?: () => void;
}

/**
 * The capsule in the middle of the header: the agent's mark in the ring that says what it is
 * doing, the session's title, and under it the project and the branch. The whole capsule is the
 * title's button. What does not fit is cut at its end; the pointer resting on the title says all of it.
 */
export function ChatTitle({ session, online, onRename }: Props) {
  const agent = agentLabel(session.agent);
  const ring = sessionRing(session, online);
  const title = sessionTitle(session);
  const text = (
    <span className="chat-title-text" title={title}>
      {title}
    </span>
  );
  const project = baseName(tildePath(session.cwd));
  return (
    <div className="chat-title glass">
      <AgentDisc
        agent={session.agent}
        ring={ring}
        size="title"
        plain
        faded={!online}
        label={ring === 'none' ? agent : strings.a11y.choice(agent, strings.bar.state[ring])}
      />
      <div className="chat-title-words">
        <h1>
          {onRename ? (
            <button
              type="button"
              className="chat-title-btn"
              title={strings.bar.rename}
              aria-haspopup="dialog"
              onClick={onRename}
            >
              {text}
            </button>
          ) : (
            text
          )}
        </h1>
        <p className="chat-title-place">
          {session.git?.branch ? `${project} · ${session.git.branch}` : project}
        </p>
      </div>
    </div>
  );
}
