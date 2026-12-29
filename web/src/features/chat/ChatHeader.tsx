import { useState } from 'react';
import type { AgentInfo, Device, Session, TodoItem } from '../../protocol/types';
import { canRename } from '../sessions/rename';
import { SessionRenameDialog } from '../sessions/SessionRenameDialog';
import { ChatBack } from './header/ChatBack';
import { ChatControls } from './header/ChatControls';
import { ChatTitle } from './header/ChatTitle';
import './header/header.css';

interface Props {
  session: Session;
  agent: AgentInfo | null;
  /** Null once the computer is no longer the account's. */
  device: Device | null;
  todos: TodoItem[];
}

/**
 * What floats over the head of the transcript: the way back where there is no sidebar, what the
 * session is, and the session's controls. The title gives way to the other two when it is long.
 */
export function ChatHeader({ session, agent, device, todos }: Props) {
  const online = device?.online ?? false;
  // The session as it was when Rename was pressed, whose name the dialog starts from.
  const [renaming, setRenaming] = useState<Session | null>(null);
  const onRename = canRename(agent, online) ? () => setRenaming(session) : undefined;

  return (
    <header className="chat-header">
      <ChatBack />
      <ChatTitle session={session} online={online} onRename={onRename} />
      <ChatControls session={session} device={device} todos={todos} onRename={onRename} />
      {renaming ? (
        <SessionRenameDialog session={renaming} onClose={() => setRenaming(null)} />
      ) : null}
    </header>
  );
}
