import { useState } from 'react';
import { ArrowLeft, CheckSquare, Square } from 'lucide-react';
import { Link } from 'react-router';
import { Popover } from '../../components/Popover';
import { compactNumber, duration } from '../../lib/format';
import { sessionTitle, strings } from '../../strings';
import { useSettings } from '../../stores/settings';
import { useNow } from '../../lib/useNow';
import { LiveEntry } from '../live/LiveEntry';
import { SessionRenameDialog } from '../sessions/SessionRenameDialog';
import { canRename } from '../sessions/rename';
import { canInterruptShared } from './attach';
import { BoardChip } from './board/BoardChip';
import { ChatSubLine } from './ChatSubLine';
import { HeaderChipFace } from './HeaderChipFace';
import type { AgentInfo, Session, TodoItem } from '../../protocol/types';

interface Props {
  session: Session;
  agent: AgentInfo | null;
  deviceName: string;
  deviceOnline: boolean;
  todos: TodoItem[];
  stopping: boolean;
  onStop: () => void;
}

export function ChatHeader({
  session,
  agent,
  deviceName,
  deviceOnline,
  todos,
  stopping,
  onStop,
}: Props) {
  // A7: a terminal-driven turn also reports `running`, but only the terminal
  // can stop it — the user has to take over first. A10: an attached session can
  // be stopped only when the device says the attachment carries an interrupt.
  const stoppable =
    session.control === 'shared' ? canInterruptShared(agent) : session.control !== 'terminal';
  const running = (session.state === 'running' || session.state === 'starting') && stoppable;
  // A checklist is part of the agent's workings: Simple does not draw it.
  const showsTodos = useSettings((s) => s.timelineDetail) === 'detailed';
  const now = useNow(session.turn ? 1000 : 0);
  const doneCount = todos.filter((t) => t.status === 'completed').length;
  const total = session.todos?.total ?? todos.length;
  const done = todos.length > 0 ? doneCount : (session.todos?.done ?? 0);
  const tokens = session.usage?.total_tokens ?? 0;
  const elapsed = session.turn ? duration(now - session.turn.started_at) : null;
  // A55: the title is a control only while the device can rename the session.
  const [renaming, setRenaming] = useState<Session | null>(null);
  const offersRename = canRename(agent, deviceOnline);

  return (
    <header className="chat-header">
      <Link to="/sessions" className="icon-btn chat-back" aria-label={strings.nav.backToSessions}>
        <ArrowLeft size={17} />
      </Link>
      <div className="chat-heading">
        <h1 className={offersRename ? 'chat-title-editable' : undefined}>
          {offersRename ? (
            <button
              type="button"
              className="chat-title-btn"
              title={strings.common.rename}
              aria-haspopup="dialog"
              onClick={() => setRenaming(session)}
            >
              <span className="chat-title-text">{sessionTitle(session)}</span>
            </button>
          ) : (
            sessionTitle(session)
          )}
        </h1>
        <ChatSubLine
          device={deviceName}
          cwd={session.cwd}
          branch={session.git ? session.git.branch : null}
        />
      </div>

      <div className="chat-header-actions">
        {showsTodos && total > 0 ? (
          <Popover
            align="end"
            className="header-chip"
            ariaLabel={strings.chat.todosTitle}
            label={
              <HeaderChipFace
                icon={<CheckSquare size={13} aria-hidden />}
                words={strings.chat.todos(done, total)}
                count={`${done}/${total}`}
              />
            }
          >
            {() => (
              <ul className="todo-list">
                {todos.map((todo) => (
                  <li key={todo.id} className={todo.status}>
                    {todo.status === 'completed' ? <CheckSquare size={13} /> : <Square size={13} />}
                    <span>{todo.text}</span>
                  </li>
                ))}
              </ul>
            )}
          </Popover>
        ) : null}

        {/* A62: drawn in both details, whenever the gateway keeps task boards. */}
        <BoardChip deviceId={session.device_id} sessionId={session.session_id} />

        {tokens > 0 || elapsed ? (
          <span className="pill quiet usage-chip">
            {tokens > 0 ? compactNumber(tokens) : null}
            {tokens > 0 && elapsed ? ' · ' : null}
            {elapsed}
          </span>
        ) : null}

        {running ? (
          <button type="button" className="btn small" onClick={onStop} disabled={stopping}>
            {stopping ? strings.chat.stopping : strings.chat.stop}
          </button>
        ) : null}

        <LiveEntry />
      </div>

      {renaming ? (
        <SessionRenameDialog session={renaming} onClose={() => setRenaming(null)} />
      ) : null}
    </header>
  );
}
