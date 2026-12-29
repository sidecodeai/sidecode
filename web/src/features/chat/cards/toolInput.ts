/**
 * What a tool was given, by field, whichever agent wrote it down. Each agent
 * names the same thing its own way, and a request relayed from a terminal
 * carries the whole input as JSON text inside another.
 */
import type { ApprovalEvent } from '../../../protocol/types';
import { joinWords } from './shellCommand';

export type ToolInput = Record<string, unknown>;

export interface Given {
  /** What the tool was given. */
  input: ToolInput;
  /** What a relay says around it: the tool's name, and in words what it is for. */
  around: ToolInput;
}

/** A relay's preview of the input: its JSON, or the text of a command by itself. */
export const PREVIEW_FIELD = 'input_preview';
export const COMMAND_FIELDS: readonly string[] = ['command', 'CommandLine'];
export const FOLDER_FIELDS: readonly string[] = ['cwd', 'Cwd'];
export const ADDRESS_FIELDS: readonly string[] = ['url', 'Url'];
export const PATH_FIELDS: readonly string[] = [
  'file_path',
  'notebook_path',
  'target_file',
  'path',
  'TargetFile',
  'AbsolutePath',
  'Path',
];

/**
 * The input apart from what a relay says around it. The relay's preview of the
 * input is read in its place; one the relay cut can no longer be read and stays
 * the text it is.
 */
export function givenIn({ tool, input = {} }: ApprovalEvent): Given {
  const { [PREVIEW_FIELD]: preview, ...around } = input;
  // Any other tool may have a field of that name, and all it was given is its input then.
  if (typeof preview !== 'string' || around.tool_name !== tool) return { input, around: {} };
  return { input: readObject(preview) ?? { [PREVIEW_FIELD]: preview }, around };
}

function readObject(text: string): ToolInput | null {
  try {
    const value: unknown = JSON.parse(text);
    return isObject(value) ? value : null;
  } catch {
    return null;
  }
}

export const isObject = (value: unknown): value is ToolInput =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/** The command as it was sent. */
export function commandIn(input: ToolInput): string | null {
  for (const field of COMMAND_FIELDS) {
    const command = commandText(input[field]);
    if (command !== null) return command;
  }
  return null;
}

/** A command that was sent as one text, or as its words; null for anything else. */
export function commandText(value: unknown): string | null {
  if (Array.isArray(value) && value.length > 0 && value.every((word) => typeof word === 'string')) {
    return joinWords(value);
  }
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

/** The first of `fields` that holds words. */
export function firstText(input: ToolInput, fields: readonly string[]): string | null {
  for (const field of fields) {
    const value = input[field];
    if (typeof value === 'string' && value.trim() !== '') return value;
  }
  return null;
}
