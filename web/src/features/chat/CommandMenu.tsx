import { useEffect, type ReactNode } from 'react';
import { cx } from '../../lib/cx';
import { strings } from '../../strings';
import { commandSections, commandSend, type CommandRow, type CommandSend } from './commands';
import './commandMenu.css';

interface Props {
  /** The rows, already filtered by what has been typed, in their order. */
  rows: readonly CommandRow[];
  /** What the agent is called, over its commands where it does not say where they are from. */
  agent: string;
  /** Index into `rows` of the row the keyboard is on. */
  highlight: number;
  /** Id of the list, for the field's `aria-controls`. */
  listId: string;
  /** Id of one row, shared with the field's `aria-activedescendant`. */
  optionId: (index: number) => string;
  /** A turn is under way. */
  running: boolean;
  /** A85: the device holds a command until the turn ends (`queuesCommands`). */
  queues: boolean;
  onHighlight: (index: number) => void;
  onTake: (row: CommandRow) => void;
}

/** What stands below the rows while a turn keeps some of them from running now (A27, A85). */
function footOf(sends: readonly CommandSend[]): string | null {
  if (sends.includes('refused')) return strings.commands.whileRunning;
  return sends.includes('queue') ? strings.commands.atTurnEnd : null;
}

/**
 * A27 — the terminal's `/` menu, above the composer. One row per command:
 * `/name` in the monospace face, the description after it, and the argument
 * placeholder at the trailing edge when the command takes one. The app's own
 * come first and under the product's name (A82); the agent's have headers when
 * there is more than one group to tell apart.
 *
 * The panel never takes focus: the field keeps it, so typing goes on filtering
 * the list, and the keyboard reaches the rows through `aria-activedescendant`.
 */
export function CommandMenu({
  rows,
  agent,
  highlight,
  listId,
  optionId,
  running,
  queues,
  onHighlight,
  onTake,
}: Props) {
  // Arrowing past the eighth row has to bring the row into view, in a list that
  // the field's own scrolling knows nothing about.
  useEffect(() => {
    const el = document.getElementById(optionId(highlight));
    if (el && typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'nearest' });
  }, [highlight, optionId]);

  /** What Send would do with a row now. One the device cannot hold until the turn ends dims. */
  const sendOf = (command: CommandRow): CommandSend =>
    commandSend(command, { running, queues, editing: false, interrupts: false });
  const foot = footOf(rows.map(sendOf));

  const row = (command: CommandRow): ReactNode => {
    const index = rows.indexOf(command);
    return (
      <li
        key={command.name}
        id={optionId(index)}
        role="option"
        aria-selected={index === highlight}
        aria-label={strings.commands.rowLabel(command.name, command.description)}
        className={cx('command-row', index === highlight && 'active', sendOf(command) === 'refused' && 'dim')}
        // The field must not lose focus to the click that takes a row.
        onMouseDown={(e) => e.preventDefault()}
        onMouseEnter={() => onHighlight(index)}
        onClick={() => onTake(command)}
      >
        <span className="mono command-name">/{command.name}</span>
        {/* One line ends where the window does; the whole of it is there for who rests on it. */}
        <span className="command-desc" title={command.description}>
          {command.description}
        </span>
        {command.argument ? <span className="command-arg">{command.argument}</span> : null}
      </li>
    );
  };

  return (
    <div className="command-menu popover-panel">
      <ul className="command-list" role="listbox" id={listId} aria-label={strings.commands.menu}>
        {commandSections(rows, agent).map(({ heading, items }) =>
          heading === null ? (
            items.map(row)
          ) : (
            <li key={heading} role="group" aria-label={heading} className="command-group">
              <span className="command-group-name" aria-hidden>
                {heading}
              </span>
              <ul className="command-group-rows" role="none">
                {items.map(row)}
              </ul>
            </li>
          ),
        )}
      </ul>
      {foot === null ? null : <p className="command-foot">{foot}</p>}
    </div>
  );
}

/**
 * A27 — what a complete first word says about the rest of the line: the command
 * and where its argument goes. It stands where the panel stood, so the field
 * does not jump when the panel closes on the space that follows the name.
 */
export function CommandHint({ command }: { command: CommandRow }) {
  return (
    <div className="command-hint popover-panel" role="note">
      <span className="mono command-name">/{command.name}</span>
      <span className="command-desc">{command.description}</span>
      {command.argument ? <span className="command-arg">{command.argument}</span> : null}
    </div>
  );
}
