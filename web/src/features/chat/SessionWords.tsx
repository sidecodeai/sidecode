import type { AgentInfo, QueuedMessage, Session } from '../../protocol/types';
import { canSetOption } from './composerState';
import { OptionPickers } from './OptionPickers';
import type { SessionOptions } from './sessionOptions';
import { UpNext } from './UpNext';

interface Props {
  session: Session;
  agent: AgentInfo | null;
  queue: QueuedMessage[];
  /** The field can take a queued message back: it can send, and holds no other one. */
  canEditQueued: boolean;
  onRemoveQueued: (queuedId: string) => void;
  onEditQueued: (item: QueuedMessage) => void;
  onSetOption: (patch: SessionOptions) => void;
}

/**
 * The words in a conversation's composer (`docs/DESIGN.md` § "The control row",
 * A43, A44): how many messages wait behind the turn, then what the session runs
 * with. The web transcribes only on the gateway, whose provider detects the
 * language, so there is no dictation language to offer among them.
 */
export function SessionWords({
  session,
  agent,
  queue,
  canEditQueued,
  onRemoveQueued,
  onEditQueued,
  onSetOption,
}: Props) {
  return (
    <>
      <UpNext
        queue={queue}
        canEdit={canEditQueued}
        onRemove={onRemoveQueued}
        onEdit={onEditQueued}
      />
      <OptionPickers
        agentId={session.agent}
        agent={agent}
        value={{
          model: session.model,
          effort: session.effort,
          speed: session.speed ?? null,
          permission_mode: session.permission_mode,
        }}
        canSet={(setting) => canSetOption(session, agent, setting)}
        onSet={onSetOption}
      />
    </>
  );
}
