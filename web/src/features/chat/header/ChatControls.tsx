import { useCallback, useId, useRef, useState } from 'react';
import { Ellipsis } from 'lucide-react';
import type { Device, Session, TodoItem } from '../../../protocol/types';
import { strings } from '../../../strings';
import { LiveSurface } from '../../live/LiveSurface';
import { useLiveEntry } from '../../live/useLiveEntry';
import { usePageEntry } from '../../live/usePageEntry';
import { useCloseSession } from '../../sessions/useCloseSession';
import { BoardConsent } from '../board/BoardConsent';
import { BoardPanel } from '../board/BoardPanel';
import { useTaskBoard } from '../board/useTaskBoard';
import { useNarrow } from '../useNarrow';
import { CallCell } from './CallCell';
import { ControlCell } from './ControlCell';
import { HeaderPanel } from './HeaderPanel';
import { SessionMenu, type MenuEntry } from './SessionMenu';
import { SubagentPanel } from './SubagentPanel';
import { TodoPanel } from './TodoPanel';
import { todoProgress } from './todoProgress';
import { TodoRing } from './TodoRing';
import { useHeaderView } from './useHeaderView';

interface Props {
  session: Session;
  /** Null once the computer is no longer the account's. */
  device: Device | null;
  todos: TodoItem[];
  /** Absent while the device cannot rename the session. */
  onRename?: () => void;
}

const MORE = '[data-opens="menu"]';

/**
 * The capsule at the header's end: how far the agent is through its list, how many tasks the board
 * has open, how many sub-agents are at work, the voice assistant while a call is on, and "…" for the
 * rest. Each opens a panel under it. On a phone the first three are in the menu, so that the title
 * has their room.
 */
export function ChatControls({ session, device, todos, onRename }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const capsule = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const [consenting, setConsenting] = useState(false);
  const narrow = useNarrow();
  const progress = todoProgress(session, todos);
  const board = useTaskBoard(session);
  // Of an offline computer nobody knows how they stand.
  const subagents = device?.online && session.subagents?.items.length ? session.subagents : null;
  const live = useLiveEntry();
  usePageEntry(live.status !== null);
  const closing = useCloseSession(session, device);
  const header = useHeaderView(live, {
    todos: progress !== null,
    board: board !== null,
    subagents: subagents !== null,
    menu: true,
  });

  const under = useCallback(() => capsule.current, []);
  /** Focus on the button of what is closing, or on "…" where that is not drawn. */
  const focusOn = useCallback((selector: string) => {
    const find = (what: string) => capsule.current?.querySelector<HTMLElement>(what);
    (find(selector) ?? find(MORE))?.focus({ preventScroll: true });
  }, []);
  const focusAssistant = useCallback(() => focusOn('.live-entry'), [focusOn]);
  const focusMore = useCallback(() => focusOn(MORE), [focusOn]);

  const { view, shut } = header;
  /** What leads out of a panel, which closes first: focus is back on its button by then. */
  const leaving = (act: () => void) => (): void => {
    shut();
    act();
  };
  const cell = { header, panelId };
  const panel = {
    id: panelId,
    within: box,
    giveFocusBack: () => focusOn(`[data-opens="${view}"]`),
    onClose: shut,
  };

  const done = progress && `${progress.done}/${progress.total}`;
  const open = board?.open ? String(board.open) : null;
  const working = subagents?.working ? String(subagents.working) : null;
  const entries: MenuEntry[] = [];
  if (narrow && done) {
    entries.push({ label: strings.bar.todos, value: done, onSelect: () => header.show('todos') });
  }
  if (narrow && board) {
    entries.push({ label: strings.bar.board, value: open, onSelect: () => header.show('board') });
  }
  if (narrow && subagents) {
    entries.push({ label: strings.bar.subagents, value: working, onSelect: () => header.show('subagents') });
  }
  if (live.status) entries.push({ label: strings.bar.assistant, onSelect: live.show });

  return (
    <div className="chat-controls" ref={box}>
      <div className="chat-capsule glass" ref={capsule}>
        {!narrow && progress ? (
          <ControlCell opens="todos" {...cell}>
            <TodoRing {...progress} />
            {strings.bar.todos} <span className="chat-cell-count">{done}</span>
          </ControlCell>
        ) : null}
        {!narrow && board ? (
          <ControlCell opens="board" {...cell}>
            {strings.bar.board} {open ? <span className="chat-cell-pill">{open}</span> : null}
          </ControlCell>
        ) : null}
        {!narrow && subagents ? (
          <ControlCell opens="subagents" {...cell}>
            {strings.bar.subagents} {working ? <span className="chat-cell-pill">{working}</span> : null}
          </ControlCell>
        ) : null}
        {live.status && live.inCall ? <CallCell live={live} giveFocusBack={focusMore} /> : null}
        <ControlCell opens="menu" label={strings.bar.more} {...cell}>
          <Ellipsis size={16} strokeWidth={1.8} aria-hidden />
        </ControlCell>
      </div>

      {view === 'todos' && progress ? (
        <HeaderPanel name={strings.bar.todos} {...panel}>
          <TodoPanel todos={todos} progress={progress} />
        </HeaderPanel>
      ) : null}
      {view === 'board' && board ? (
        <HeaderPanel name={strings.chat.board.title} {...panel}>
          <BoardPanel
            deviceId={session.device_id}
            sessionId={session.session_id}
            entry={board.entry}
            onEnable={leaving(() => setConsenting(true))}
            onLeave={shut}
          />
        </HeaderPanel>
      ) : null}
      {view === 'subagents' && subagents ? (
        <HeaderPanel name={strings.bar.subagents} {...panel}>
          <SubagentPanel subagents={subagents} />
        </HeaderPanel>
      ) : null}
      {view === 'menu' ? (
        <HeaderPanel {...panel}>
          <SessionMenu
            session={session}
            device={device}
            entries={entries}
            onRename={onRename && leaving(onRename)}
            onCloseSession={closing.close && leaving(closing.close)}
            onLeave={shut}
          />
        </HeaderPanel>
      ) : null}
      <LiveSurface entry={live} under={under} giveFocusBack={focusAssistant} />
      <BoardConsent open={consenting} onClose={() => setConsenting(false)} />
      {closing.dialog}
    </div>
  );
}
