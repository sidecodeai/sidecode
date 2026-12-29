/**
 * What a request holds that its card has not said or drawn by itself. A person
 * decides on what will happen, not on a summary of it. So whatever is left is
 * laid out under the name its agent gave it, and a name nobody here knows is no
 * exception; what is known to make a command or a change more than it looks is
 * put into words. Only the few fields that make no difference to what will
 * happen wait behind "Details".
 */
import { namedIn, type AskKind } from './askKind';
import { addsNothing, REASON_FIELDS } from './askReason';
import { changesEveryMatch, patchSays } from './editPatch';
import { bareCommand } from './shellCommand';
import {
  COMMAND_FIELDS,
  commandText,
  firstText,
  FOLDER_FIELDS,
  PREVIEW_FIELD,
  type Given,
  type ToolInput,
} from './toolInput';

/** What the card says and draws by itself. */
export interface OnCard {
  kind: AskKind;
  reason: string | null;
  command: string | null;
  /** The thing asked for, as the input names it. */
  subject: string | null;
  /** Where it would happen, as the request says it. */
  cwd: string | null;
  /** The device cut what the tool was given, which the card says. */
  isInputCut: boolean;
  isChangeDrawn: boolean;
  isAccessInWords: boolean;
}

export type AskNote =
  | { says: 'noSandbox' | 'everyMatch' | 'inBackground' }
  /** Codex would write anywhere in the folder from then on. */
  | { says: 'alsoWrites'; folder: string };

export interface GivenField {
  name: string;
  /** A text as it is, anything else as JSON. */
  text: string;
}

export interface Unsaid {
  notes: AskNote[];
  fields: GivenField[];
  /** Something is left out that makes no difference, so all the tool was given is offered as it came. */
  more: boolean;
}

/** Fields that make no difference: how long to wait, which part of a file is read, what the agent says beside. */
const ASIDE: Partial<Record<AskKind, readonly string[]>> = {
  shell: ['description', 'timeout', 'command_actions', 'WaitMsBeforeAsync'],
  read: ['offset', 'limit', 'pages', 'format', 'StartLine', 'EndLine'],
};
const ASIDE_ANYWHERE = ['reason', 'toolSummary', 'variant'];

/** Where the command on the card may have come from. */
const COMMANDS = [...COMMAND_FIELDS, PREVIEW_FIELD];

/** Fields that are said in words, where they ask for anything. */
const BACKGROUND_FIELDS = ['run_in_background', 'is_background', 'IsDaemon'];
const FLAGS = ['dangerouslyDisableSandbox', 'replace_all', ...BACKGROUND_FIELDS];
const ROOT_FIELDS = ['grantRoot', 'grant_root'];

type Fate = 'said' | 'aside' | 'laidOut';

export function unsaid({ input, around }: Given, card: OnCard): Unsaid {
  const fates = [
    ...Object.entries(around).map(([name, value]) => ({ name, value, fate: relayedFate(name, value, card) })),
    ...Object.entries(input).map(([name, value]) => ({ name, value, fate: fateOf(name, input, card) })),
  ];
  return {
    notes: card.kind === 'tool' ? [] : notesIn(input),
    fields: fates.flatMap(({ name, value, fate }) => (fate === 'laidOut' ? [{ name, text: asText(value) }] : [])),
    more: fates.some(({ fate }) => fate === 'aside'),
  };
}

/** A relay says the tool's name over again, and describes in Claude Code's words any tool but a command. */
function relayedFate(name: string, value: unknown, { reason, command }: OnCard): Fate {
  if (name === 'tool_name') return 'said';
  if (name !== 'description') return 'laidOut';
  return addsNothing(value, reason, command) ? 'said' : 'aside';
}

function fateOf(name: string, input: ToolInput, card: OnCard): Fate {
  // Nobody here knows what such a tool does with an argument, whatever it is called.
  if (card.kind === 'tool') return 'laidOut';
  if (input[name] === null || isInWords(name, input, card) || isOnCard(name, input, card)) return 'said';
  const isAside = ASIDE_ANYWHERE.includes(name) || ASIDE[card.kind]?.includes(name);
  return isAside || holdsCommand(name, input, card) ? 'aside' : 'laidOut';
}

function isInWords(name: string, input: ToolInput, card: OnCard): boolean {
  const value = input[name];
  if (name === 'permissions') return card.isAccessInWords;
  if (REASON_FIELDS.includes(name)) return addsNothing(value, card.reason, card.command);
  if (FLAGS.includes(name)) return typeof value === 'boolean';
  return ROOT_FIELDS.includes(name) && (value === '' || value === firstText(input, ROOT_FIELDS));
}

/** Whether the card shows the value in the place it has for a field of that name. */
function isOnCard(name: string, input: ToolInput, card: OnCard): boolean {
  if (card.isChangeDrawn && patchSays(name, input)) return true;
  const shown = placeFor(name, card);
  return shown !== undefined && (input[name] === '' || input[name] === shown);
}

/** What the card shows for a field of that name; undefined where it has no place for one. */
function placeFor(name: string, { kind, command, subject, cwd }: OnCard): string | null | undefined {
  if (COMMANDS.includes(name)) return command;
  if (FOLDER_FIELDS.includes(name)) return cwd;
  return namedIn(kind).includes(name) ? subject : undefined;
}

/** Whether the command on the card is the one in the field, where it came in a call of a shell or as its words. */
function holdsCommand(name: string, input: ToolInput, { command, isInputCut }: OnCard): boolean {
  const sent = COMMANDS.includes(name) ? commandText(input[name]) : null;
  return sent !== null && bareCommand(sent, { cut: isInputCut }) === command;
}

/** What makes a command or a change more than it looks, the gravest first. */
function notesIn(input: ToolInput): AskNote[] {
  const folder = firstText(input, ROOT_FIELDS);
  const notes: AskNote[] = [];
  if (input.dangerouslyDisableSandbox === true) notes.push({ says: 'noSandbox' });
  if (folder !== null) notes.push({ says: 'alsoWrites', folder });
  if (changesEveryMatch(input)) notes.push({ says: 'everyMatch' });
  if (BACKGROUND_FIELDS.some((field) => input[field] === true)) notes.push({ says: 'inBackground' });
  return notes;
}

/** Anything but a text is JSON on one line, and so is a text nobody would see. */
function asText(value: unknown): string {
  if (typeof value === 'string' && value.trim() !== '') return value;
  return JSON.stringify(value, null, 1).replace(/,\n */g, ', ').replace(/\n */g, '');
}
