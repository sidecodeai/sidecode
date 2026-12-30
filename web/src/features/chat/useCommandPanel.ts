/**
 * A27 — the terminal's `/` menu, as the field drives it. The draft is a
 * command's while it is a slash and a partial name; a complete first word the
 * session offers is what Send runs, and anything else is text, the way a
 * terminal treats an unknown slash. The field keeps the focus throughout, so
 * the rows are reached through `aria-activedescendant`.
 */
import { useCallback, useId, useState, type KeyboardEvent } from 'react';
import type { Command } from '../../protocol/types';
import { commandQuery, completionFor, filterCommands, matchCommand } from './commands';

export interface CommandPanel {
  /** The commands the partial name leaves, in the device's order; none while the panel is shut. */
  rows: Command[];
  /** Index into `rows` of the row the keyboard is on. */
  highlight: number;
  onHighlight: (index: number) => void;
  listId: string;
  optionId: (index: number) => string;
  /** The command a complete first word names, for the hint that takes the panel's place; none while that is shut. */
  named: Command | null;
  take: (command: Command) => void;
  /** True when the key was the panel's. */
  onKeyDown: (e: KeyboardEvent<HTMLTextAreaElement>) => boolean;
}

interface Options {
  /** What the session offers now; empty while the field is not a command's. */
  commands: readonly Command[];
  text: string;
  /** Writes a completion into the field. */
  onTake: (completion: string) => void;
  /** The field holds what was sent before, which is not typed: list and hint are for it once it is changed. */
  shut: boolean;
}

export function useCommandPanel({ commands, text, onTake, shut }: Options): CommandPanel {
  const [highlight, setHighlight] = useState(0);
  const [dismissed, setDismissed] = useState(false);
  const [drawnFor, setDrawnFor] = useState(text);
  const listId = useId();

  // A changed draft is a changed list, so the highlight goes back to the first
  // match and a panel that Esc put away is open again.
  if (drawnFor !== text) {
    setDrawnFor(text);
    setHighlight(0);
    setDismissed(false);
  }

  const query = commandQuery(text);
  const rows = query === null || dismissed || shut ? [] : filterCommands(commands, query);
  const at = Math.min(highlight, rows.length - 1);

  const optionId = useCallback((index: number) => `${listId}-command-${index}`, [listId]);
  /** Take a row: `/name ` when it takes an argument, `/name` when it does not. */
  const take = (command: Command) => onTake(completionFor(command));

  /**
   * While the panel is open the arrows, Tab, Enter and Esc belong to it. Enter
   * takes the highlighted row; when the field already holds exactly what taking
   * it would write, the key is Send's, which runs the command — the terminal's
   * second Enter.
   */
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>): boolean => {
    const row = rows[at];
    if (!row) return false;
    const takes =
      (e.key === 'Tab' && !e.shiftKey) ||
      (e.key === 'Enter' && !e.shiftKey && completionFor(row) !== text);
    if (takes) take(row);
    else if (e.key === 'ArrowDown') setHighlight((at + 1) % rows.length);
    else if (e.key === 'ArrowUp') setHighlight((at + rows.length - 1) % rows.length);
    else if (e.key === 'Escape') setDismissed(true);
    else return false;
    e.preventDefault();
    return true;
  };

  return {
    rows,
    highlight: at,
    onHighlight: setHighlight,
    listId,
    optionId,
    named: shut ? null : (matchCommand(commands, text)?.command ?? null),
    take,
    onKeyDown,
  };
}
