/**
 * What a slash opens over the field: the list of commands, the hint of the one that the first word names
 * (A27), or the past sessions behind `/resume` (A81).
 *
 * The menus of the row under it open upwards over the same place, so it does not show while one is open. It is
 * kept meanwhile, and so is back as it was scrolled, with the same row marked.
 */
import { CommandHint, CommandMenu } from './CommandMenu';
import { PastSessionList } from './PastSessionList';
import type { CommandPanel } from './useCommandPanel';
import type { PastList } from './usePastSessions';
import { usePressGuard } from './usePressGuard';

interface Props {
  panel: CommandPanel;
  past: PastList;
  /** A menu of the row is open. */
  isCovered: boolean;
  /** What the agent is called, over its commands where it does not say where they are from. */
  agent: string;
  /** A turn is under way. */
  running: boolean;
  /** A85: the device holds a command until the turn ends (`queuesCommands`). */
  queues: boolean;
}

export function SlashPanel({ panel, past, isCovered, agent, running, queues }: Props) {
  // It can come back under the finger or the mouse that shut the menu. For a moment that takes no row and marks
  // none.
  const isMeant = usePressGuard(!isCovered);
  const marks = (onHighlight: (index: number) => void) => (index: number): void => {
    if (isMeant()) onHighlight(index);
  };
  return (
    <div
      className="slash-panel"
      style={isCovered ? { visibility: 'hidden' } : undefined}
      onClickCapture={(e) => {
        if (!isMeant()) e.stopPropagation();
      }}
    >
      {past.isOpen ? (
        <PastSessionList past={{ ...past, onHighlight: marks(past.onHighlight) }} />
      ) : panel.rows.length > 0 ? (
        <CommandMenu
          rows={panel.rows}
          agent={agent}
          highlight={panel.highlight}
          listId={panel.listId}
          optionId={panel.optionId}
          running={running}
          queues={queues}
          onHighlight={marks(panel.onHighlight)}
          onTake={panel.take}
        />
      ) : panel.named && past.words === null ? (
        <CommandHint command={panel.named} />
      ) : null}
    </div>
  );
}
