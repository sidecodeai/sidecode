/**
 * What an approval asks for, read out of the event: the command, the change,
 * the access or the thing the agent wants, each in full, and whatever else the
 * request holds. The title alone is not enough to decide on. It is one line, cut
 * at 200 characters, of whatever the tool was given.
 */
import { filesNamed } from '../../../lib/filesNamed';
import { tildePath } from '../../../lib/format';
import { isFileKind, stepObject } from '../../../lib/steps';
import type { ApprovalEvent, DiffInfo } from '../../../protocol/types';
import { grantsIn, type Grant } from './accessAsked';
import { askedKind, namedIn, type AskKind } from './askKind';
import { reasonOf } from './askReason';
import { editPatch } from './editPatch';
import { bareCommand } from './shellCommand';
import { commandIn, firstText, FOLDER_FIELDS, givenIn, PREVIEW_FIELD, type ToolInput } from './toolInput';
import { unsaid, type Unsaid } from './unsaid';

export interface ApprovalAsk extends Name, Unsaid {
  kind: AskKind;
  /** Why, in the agent's own words. */
  reason: string | null;
  /** The whole command, as it will run. */
  command: string | null;
  /** The access asked for, part by part; null where it is none, or has a part there are no words for. */
  grants: Grant[] | null;
  /** The change it would make. */
  diff: DiffInfo | null;
  /** Where it would run, when the request says so. */
  cwd: string | null;
  /** The device cut what it sent; the whole of it can be asked for. */
  cut: boolean;
}

interface Name {
  /** The thing in a few words: a file's name, a host, a query, a tool. Empty where there is nothing to name. */
  object: string;
  /** How many files there are beside that one, which the request counts and does not name. */
  others: number;
  /** The same in full where the few words leave something out: a path, an address, a tool's whole name. */
  full: string | null;
}

export function approvalAsk(event: ApprovalEvent): ApprovalAsk {
  const given = givenIn(event);
  const { input } = given;
  const kind = askedKind(event, input);
  const command = kind === 'shell' ? shellCommand(event, input) : null;
  const reason = reasonOf(event, kind, given, command);
  const subject = firstText(input, namedIn(kind));
  const name = nameOf(kind, event, input, command ?? subject);
  const isInputCut = event.input_truncated === true;
  const cut = isInputCut || event.diff?.patch_truncated === true;
  const diff = changeOf(kind, event, input, name.full ?? name.object, cut);
  const grants = kind === 'access' ? grantsIn(input.permissions) : null;
  const cwd = kind === 'tool' ? null : firstText(input, FOLDER_FIELDS);
  const drawn = { isChangeDrawn: diff !== null, isAccessInWords: grants !== null };
  const left = unsaid(given, { kind, reason, command, subject, cwd, isInputCut, ...drawn });
  return { kind, reason, command, grants, diff, cwd, cut, ...name, ...left };
}

/** What will run, or the nearest thing to it a relay or an old device sent. */
function shellCommand(event: ApprovalEvent, input: ToolInput): string {
  const sent = commandIn(input) ?? firstText(input, [PREVIEW_FIELD]) ?? event.title;
  return bareCommand(sent, { cut: event.input_truncated });
}

/** The thing asked for, by what its input names it or else by the title. */
function nameOf(kind: AskKind, event: ApprovalEvent, input: ToolInput, given: string | null): Name {
  if (kind === 'access' || kind === 'todo') return { object: '', others: 0, full: null };
  if (kind === 'tool') return toolName(event, input);
  const { first, more: others } = filesNamed(kind, event);
  const whole = others > 0 ? first : (given ?? first);
  const object = stepObject(kind, whole, event.tool);
  if (kind === 'shell') return { object, others, full: ranBy(event) };
  const full = isFileKind(kind) ? tildePath(whole) : whole;
  return { object, others, full: full === object || full === '' ? null : full };
}

/**
 * A tool goes by its own name. The title of an MCP server's is the end of that
 * name, which reads better alone; any other title is what the tool was given,
 * and is said where none of its arguments says it.
 */
function toolName({ tool, title, reason }: ApprovalEvent, input: ToolInput): Name {
  if (title !== '' && title !== tool && tool.endsWith(title)) return { object: title, others: 0, full: tool };
  const isSaid =
    ['', tool, reason].includes(title) ||
    Object.values(input).some((value) => typeof value === 'string' && value.includes(title));
  return { object: tool || title, others: 0, full: isSaid || tool === '' ? null : title };
}

const SHELLS = /^(?:bash|shell|execute|run_terminal_command)$/i;

/** The tool that would run the command, where neither the device nor its name says that it is a shell. */
const ranBy = ({ tool, tool_kind: kind }: ApprovalEvent): string | null =>
  kind === 'shell' || SHELLS.test(tool) ? null : tool;

function changeOf(
  kind: AskKind,
  event: ApprovalEvent,
  input: ToolInput,
  path: string,
  cut: boolean,
): DiffInfo | null {
  if (event.diff?.patch) return event.diff;
  if (kind !== 'edit' && kind !== 'write') return null;
  return editPatch(path, input, cut);
}
