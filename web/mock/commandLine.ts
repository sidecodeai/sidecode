/**
 * A85 — a message that is the line of a slash command, read as a device reads it (PROTOCOL §6.3): a slash
 * with a name right behind it, alone or with a blank and anything else behind that, and the session offers a
 * command of that name or, failing that, one that is called so as well. Every other text is a message, and
 * so is any that brings files.
 */
import type { AgentId, Command } from '../src/protocol/types';

export interface CommandLine {
  command: Command;
  argument?: string;
}

const LINE = /^\/([a-z0-9_:.-]+)(?:[ \t]([\s\S]*))?$/i;

/** The command a text runs and the words behind it, or null for a message. */
export function commandLine(text: string, offered: readonly Command[]): CommandLine | null {
  const line = LINE.exec(text);
  if (!line) return null;
  const typed = line[1]!.toLowerCase();
  const command =
    offered.find(({ name }) => name === typed) ??
    offered.find(({ aliases = [] }) => aliases.some((alias) => alias.toLowerCase() === typed));
  if (!command) return null;
  const argument = (line[2] ?? '').trim();
  return argument === '' ? { command } : { command, argument };
}

/** The agents whose lists tell of every command whether words may follow it. */
const TELLS_OF_WORDS: readonly AgentId[] = ['claude', 'codex'];

/**
 * Why a device refuses a command at once: words behind one that takes none. It knows that of those that need
 * no turn (A82), and of Claude Code's and Codex's; another agent's may take words and not say so.
 */
export function refusesWords(agent: AgentId, { command, argument }: CommandLine): string | null {
  const takesNone =
    command.anytime === true || (TELLS_OF_WORDS.includes(agent) && command.argument === undefined);
  return takesNone && argument !== undefined ? `/${command.name} takes no argument` : null;
}

/** What `session.command` runs. One of Codex's that takes no words runs without them there. */
export function commandNow(agent: AgentId, command: Command, words: string): CommandLine {
  const drops = agent === 'codex' && command.anytime !== true && command.argument === undefined;
  return words === '' || drops ? { command } : { command, argument: words };
}

/**
 * What a terminal takes of what is held for it once it is idle, and what goes on waiting: the messages up to
 * the first command together, or that command alone.
 */
export function takenNext<T extends { line: CommandLine | null }>(held: readonly T[]): [taken: T[], left: T[]] {
  const first = held.findIndex(({ line }) => line !== null);
  const end = first === -1 ? held.length : Math.max(first, 1);
  return [held.slice(0, end), held.slice(end)];
}
