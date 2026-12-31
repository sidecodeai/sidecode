/**
 * A27, A82 — reading the composer's draft as a slash command: which rows the
 * list has for it, and where it goes when it is sent.
 *
 * Everything here is pure, so the panel, the send routing and the tests all
 * read the draft the same way. A device's names obey `Command.name` of
 * PROTOCOL.md §4.11: lower case, `[a-z0-9_:.-]`, never with the slash. The cases
 * are in `fixtures/interface/app-commands.json`.
 */
import type { Command } from '../../protocol/types';
import { strings } from '../../strings';
import { appCommands, TERMINAL_ONLY, type AppControl } from './appCommands';

/** What a slash may name now. */
export interface Offer {
  /** What the conversation has a control for, which the app's own commands open. */
  readonly can: readonly AppControl[];
  /** What the session's agent offers, in the device's order. */
  readonly commands: readonly Command[];
}

/** One of them as the list has it. */
export interface CommandRow {
  readonly name: string;
  readonly description: string;
  /** Stands for what may follow the name; absent when the command takes nothing. */
  readonly argument?: string;
  /** What it stands under: the product's name for the app's own, else where the device says it is from. */
  readonly group?: string;
  /** The control it opens, if it is the app's own. */
  readonly does?: AppControl;
  /** The agent runs it, and only between turns. */
  readonly waitsForTurn: boolean;
}

/** The draft while the name is still being typed: a slash and nothing after it. */
const QUERY = /^\/([a-z0-9_:.-]*)$/i;

/** A complete first word, and whatever was typed after it. */
const TYPED = /^\/([a-z0-9_:.-]+)(?:[ \t]+([\s\S]*))?$/i;

export interface TypedCommand {
  name: string;
  /** Absent when nothing but whitespace followed the name. */
  argument?: string;
}

/**
 * The partial name the panel filters on, or null when the draft is not a
 * command being typed. `/` alone is an empty query, which is the whole list —
 * that is the keystroke the panel opens on.
 */
export function commandQuery(draft: string): string | null {
  const match = QUERY.exec(draft);
  return match ? (match[1] ?? '').toLowerCase() : null;
}

/** The draft read as `/name argument`, whether or not any agent offers it. */
export function typedCommand(draft: string): TypedCommand | null {
  const match = TYPED.exec(draft);
  if (!match) return null;
  const argument = (match[2] ?? '').trim();
  return {
    name: (match[1] ?? '').toLowerCase(),
    ...(argument.length > 0 ? { argument } : {}),
  };
}

/* ------------------------------------------------------------ the rows */

/** A row, and every name it is found by, its own first. */
interface Listed {
  readonly row: CommandRow;
  readonly names: readonly string[];
}

const ownRows = (can: Offer['can']): Listed[] =>
  appCommands()
    .filter(({ does }) => can.includes(does))
    .map((command) => ({
      row: { ...command, group: strings.compose.appCommands, waitsForTurn: false },
      names: [command.name],
    }));

const deviceRow = ({ aliases = [], anytime = false, ...command }: Command): Listed => ({
  row: { ...command, waitsForTurn: !anytime },
  names: [command.name, ...aliases].map((name) => name.toLowerCase()),
});

/** The app's own, then the device's but for those that one of the app's stands for. */
function listed({ can, commands }: Offer): Listed[] {
  const own = ownRows(can);
  const taken = new Set(own.map(({ row }) => row.name));
  return [...own, ...commands.map(deviceRow).filter(({ names: [name] }) => !taken.has(name ?? ''))];
}

/** The rows for a partial name, by the names and the aliases it begins. Null offers nothing. */
export function commandRows(draft: string, offer: Offer | null): CommandRow[] {
  const query = commandQuery(draft);
  if (query === null || offer === null) return [];
  return listed(offer)
    .filter(({ names }) => names.some((name) => name.startsWith(query)))
    .map(({ row }) => row);
}

/** What a complete first word names: a command by that name, before one that is only also called so. */
export function commandNamed(draft: string, offer: Offer | null): CommandRow | null {
  const typed = typedCommand(draft);
  if (typed === null || offer === null) return null;
  const all = listed(offer);
  const found =
    all.find(({ names: [name] }) => name === typed.name) ?? all.find(({ names }) => names.includes(typed.name));
  return found?.row ?? null;
}

/* ------------------------------------------------------ where it goes */

export type Destination =
  /** A control of the app's opens, and nothing is sent. */
  | { readonly goes: 'app'; readonly does: AppControl; readonly argument?: string }
  /** The device runs it. */
  | { readonly goes: 'device'; readonly command: CommandRow; readonly argument?: string }
  /** It means something only in a terminal, so nothing is sent. */
  | { readonly goes: 'terminal'; readonly name: string }
  /** Ordinary words, which is how a terminal treats an unknown slash as well. */
  | { readonly goes: 'message' };

const MESSAGE: Destination = { goes: 'message' };

const isTerminalOnly = (name: string): boolean =>
  TERMINAL_ONLY.includes(name) || appCommands().some((command) => command.name === name);

/** Where a draft goes when it is sent. One of the app's that has no control here is as good as the terminal's. */
export function destinationOf(draft: string, offer: Offer | null): Destination {
  const typed = typedCommand(draft);
  if (typed === null || offer === null) return MESSAGE;
  const { name, argument } = typed;
  const command = commandNamed(draft, offer);
  const behind = argument === undefined ? {} : { argument };
  if (command?.does !== undefined) {
    return { goes: 'app', does: command.does, ...(command.argument === undefined ? {} : behind) };
  }
  if (command !== null) return { goes: 'device', command, ...behind };
  return argument === undefined && isTerminalOnly(name) ? { goes: 'terminal', name } : MESSAGE;
}

/* ------------------------------------------------------ while a turn runs */

/** What sending a command of the agent's does (A27, A85). */
export type CommandSend =
  /** `session.command`: it runs now. */
  | 'now'
  /** Its line waits in the queue, or goes back to its place there. */
  | 'queue'
  /** The turn is stopped, and it runs. */
  | 'interrupt'
  /** A turn is in its way and the device cannot hold it, so the words stay in the field. */
  | 'refused';

interface Moment {
  /** A turn is under way. */
  readonly running: boolean;
  /** The agent lists `queue_commands`. */
  readonly queues: boolean;
  /** The field holds an entry taken out of the queue (A43). */
  readonly editing: boolean;
  /** Sent with what stops the turn. */
  readonly interrupts: boolean;
}

/** An edited entry goes back to the queue whatever it has become; any other command waits for a turn alone. */
export function commandSend(
  { waitsForTurn }: Pick<CommandRow, 'waitsForTurn'>,
  { running, queues, editing, interrupts }: Moment,
): CommandSend {
  const goesBack = editing && queues;
  if (!goesBack && !(running && waitsForTurn)) return 'now';
  if (!queues) return 'refused';
  return interrupts ? 'interrupt' : 'queue';
}

/* ------------------------------------------------------- how it is drawn */

export interface CommandSection {
  /** Null where nothing has to be said of where they are from. */
  heading: string | null;
  items: CommandRow[];
}

/**
 * The rows in the order they are drawn, by where they are from, in the order the
 * groups first appear. The app's own always have their heading, and an agent's
 * without a group stand under its name behind them. Without them those have none,
 * nor has the only group of an agent's, as it would say nothing.
 */
export function commandSections(rows: readonly CommandRow[], agent: string): CommandSection[] {
  const groups = new Map<string | undefined, CommandRow[]>();
  for (const row of rows) groups.set(row.group, [...(groups.get(row.group) ?? []), row]);
  const hasOwn = rows[0]?.does !== undefined;
  const isPlain = groups.size === 1 && !hasOwn;
  return [...groups].map(([group = hasOwn ? agent : null, items]) => ({ heading: isPlain ? null : group, items }));
}

/**
 * What taking a row writes into the field: `/name ` when the command takes an
 * argument, so the hint shows where it goes, and `/name` when it does not, so
 * a second Enter runs it.
 */
export function completionFor({ name, argument }: Pick<CommandRow, 'name' | 'argument'>): string {
  return argument ? `/${name} ` : `/${name}`;
}
