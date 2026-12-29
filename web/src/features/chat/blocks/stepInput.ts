/**
 * What the details of a step show of a tool call's input: the command, a
 * sub-agent's brief and a to-do list by themselves, a few words beside the
 * tool's name, and everything else as it was sent. What the title or the patch
 * already says is not said twice.
 */
import type { StepKind } from '../../../lib/steps';
import type { ToolCallEvent } from '../../../protocol/types';
import { commandThatRan } from '../cards/shellCommand';
import { commandIn } from '../cards/toolInput';

export interface TodoLine {
  readonly text: string;
  readonly done: boolean;
}

export interface StepInput {
  /** What the agent says the call is for, the folder it ran in: words that need no box. */
  readonly notes: readonly string[];
  readonly command?: string;
  readonly prompt?: string;
  readonly todos?: readonly TodoLine[];
  readonly rest?: Readonly<Record<string, unknown>>;
}

const COMMAND = ['command', 'CommandLine'];
const TODOS = ['todos', 'items', 'plan'];
const NOTES: Partial<Record<StepKind, readonly string[]>> = {
  shell: ['description', 'cwd', 'Cwd'],
  read: ['cwd', 'Cwd'],
  subagent: ['subagent_type'],
};
const IN_THE_PATCH = ['old_string', 'new_string', 'content', 'edits', 'patch', 'changes', 'diff'];

export function stepInput(event: ToolCallEvent, kind: StepKind): StepInput {
  const left = new Map(Object.entries(event.input ?? {}));
  const take = (keys: readonly string[]): string | undefined => {
    const key = keys.find((candidate) => isText(left.get(candidate)));
    const text = key === undefined ? undefined : (left.get(key) as string);
    if (key !== undefined) left.delete(key);
    return text;
  };
  const command = commandOf(event, kind);
  if (command !== undefined) for (const key of COMMAND) left.delete(key);
  const prompt = kind === 'subagent' ? take(['prompt']) : undefined;
  const todos = kind === 'todo' ? takeTodos(left) : undefined;
  const notes = (NOTES[kind] ?? []).flatMap((key) => take([key]) ?? []);
  for (const [key, value] of left) if (isInTitle(key, value, event.title)) left.delete(key);
  if (event.diff?.patch !== undefined) for (const key of IN_THE_PATCH) left.delete(key);
  return { notes, command, prompt, todos, rest: left.size > 0 ? Object.fromEntries(left) : undefined };
}

const isText = (value: unknown): value is string => typeof value === 'string' && value.trim() !== '';

/**
 * What a step ran, all of it. The title a device gives a shell step is the first
 * line of it alone. Codex reads files with a command as well, and the title of
 * a reading is the file.
 */
export function commandOf(event: ToolCallEvent, kind: StepKind): string | undefined {
  if (kind !== 'shell' && kind !== 'read') return undefined;
  const sent = commandIn(event.input ?? {}) ?? (kind === 'shell' ? titleOf(event) : undefined);
  return sent === undefined ? undefined : commandThatRan(sent);
}

/** What the agent wrote a command is for, in one line. Not every agent does. */
export function descriptionOf({ input }: ToolCallEvent): string | undefined {
  const words = input?.description;
  return isText(words) ? words.trim().split('\n', 1)[0] : undefined;
}

/** What the device calls the call, or undefined where that is only the tool's own name. */
export const titleOf = ({ title, tool }: ToolCallEvent): string | undefined =>
  title && title !== tool ? title : undefined;

/** A title is a value of the input, a path without the folder the session is in, or a pattern and where it was looked for. */
function isInTitle(key: string, value: unknown, title: string): boolean {
  if (typeof value !== 'string' || !title) return false;
  if (value === title) return true;
  if (key === 'pattern' || key === 'query') return title.startsWith(`${value} in `);
  return key.endsWith('path') && value.endsWith(`/${title}`);
}

function takeTodos(left: Map<string, unknown>): readonly TodoLine[] | undefined {
  const key = TODOS.find((candidate) => Array.isArray(left.get(candidate)));
  if (key === undefined) return undefined;
  const lines = (left.get(key) as unknown[]).flatMap((value) => todoLine(value) ?? []);
  if (lines.length < (left.get(key) as unknown[]).length) return undefined;
  left.delete(key);
  return lines;
}

function todoLine(value: unknown): TodoLine | null {
  if (typeof value !== 'object' || value === null) return null;
  const { content, text, step, status } = value as Record<string, unknown>;
  const words = [content, text, step].find(isText);
  return words === undefined ? null : { text: words, done: status === 'completed' };
}
