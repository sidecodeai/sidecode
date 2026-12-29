/** What kind of thing an approval asks for, and where its input names the thing. */
import { stepKind, type StepKind } from '../../../lib/steps';
import type { ApprovalEvent } from '../../../protocol/types';
import { ADDRESS_FIELDS, commandIn, firstText, isObject, PATH_FIELDS, type ToolInput } from './toolInput';

/** A step an agent would take, or access it has not got, which Codex asks for by itself. */
export type AskKind = StepKind | 'access';

export function askedKind(event: ApprovalEvent, input: ToolInput): AskKind {
  const kind = stepKind(event.tool_kind);
  if (kind === 'tool' && event.tool_kind !== 'mcp') return ownToolKind(event, input);
  // A page has an address; without one the web was asked a question.
  if (kind === 'web' && firstText(input, ADDRESS_FIELDS) === null && !/^\w+:\/\//.test(event.title)) return 'search';
  return kind;
}

/**
 * The kind of a tool that is no server's and that the device has none for. Grok
 * Build used to call every request `other`, a command included, and an app
 * meets devices of any age.
 */
function ownToolKind({ tool }: ApprovalEvent, input: ToolInput): AskKind {
  if (tool.toLowerCase() === 'permissions' && isObject(input.permissions)) return 'access';
  return commandIn(input) === null ? 'tool' : 'shell';
}

const NAMED_IN: Partial<Record<AskKind, readonly string[]>> = {
  read: PATH_FIELDS,
  edit: PATH_FIELDS,
  write: PATH_FIELDS,
  search: ['query', 'pattern'],
  web: ADDRESS_FIELDS,
  subagent: ['description'],
};

/**
 * The fields that name a thing of this kind. What they say is surer than the
 * title, for which an agent may send a whole sentence.
 */
export const namedIn = (kind: AskKind): readonly string[] => NAMED_IN[kind] ?? [];
