/**
 * An agent's step in few words: which kind of thing it did, and to what. The
 * device writes a step's title for a wide line, a whole path or command; here
 * it is cut to the part a person would say.
 */
import type { ToolKind } from '../protocol/types';
import { strings } from '../strings';

const KINDS = ['shell', 'read', 'edit', 'write', 'search', 'web', 'tool', 'subagent', 'todo'] as const;

export type StepKind = (typeof KINDS)[number];

const isStepKind = (kind: string | undefined): kind is StepKind =>
  KINDS.some((known) => known === kind);

/** A tool the protocol has no kind of its own for, an MCP server's included, is just a tool. */
export function stepKind(toolKind: ToolKind | undefined): StepKind {
  return isStepKind(toolKind) ? toolKind : 'tool';
}

/** Whether the step is about files, which its title then names. */
export const isFileKind = (kind: StepKind): boolean => kind === 'read' || kind === 'edit' || kind === 'write';

/** What the step was done to, or the tool's own name where the title says nothing. */
export function stepObject(kind: StepKind, title: string, tool = ''): string {
  const line = firstLine(kind === 'shell' ? withoutCd(title) : title);
  if (line === '') return tool;
  switch (kind) {
    case 'read':
    case 'edit':
    case 'write':
      return fileName(line);
    case 'web':
      return host(line);
    default:
      return line;
  }
}

/** "Running pytest -k refresh": the step an agent is on. */
export function nowPhrase(kind: StepKind, object: string): string {
  return strings.steps.now[kind](object).trim();
}

/** One `cd` or more, each into a folder, quoted or not, and each with something after its `&&`. */
const LEADING_CD = /^\s*(?:cd\s+(?:"[^"]*"|'[^']*'|\\.|[^\s;&|"'\\])+\s*&&\s*(?:\\\s+)?(?=[^\s\\]))+/;

/**
 * Agents enter the project's folder before most commands, which says nothing
 * about the command: `cd web && npm test` is `npm test`. A `cd` that nothing
 * follows is the command.
 */
function withoutCd(command: string): string {
  return command.replace(LEADING_CD, '');
}

/** The first line with anything on it, without the backslash that continues it. */
function firstLine(text: string): string {
  const line = text.split('\n').find((candidate) => candidate.trim() !== '') ?? '';
  return line.replace(/\s*\\\s*$/, '').trim();
}

/**
 * The last segment of a path, whichever way its slashes lean. A title that is a
 * sentence with a slash in it, "4 files in tests/ and auth/", would leave a
 * scrap that starts with a space, and stays whole.
 */
function fileName(path: string): string {
  const name = path.replace(/(.)[\\/]+$/, '$1').split(isWindowsPath(path) ? /[\\/]/ : '/').at(-1) ?? '';
  return name === '' || name.startsWith(' ') ? path : name;
}

/** A backslash is a letter like any other in a Unix file name. */
function isWindowsPath(path: string): boolean {
  return /^[a-z]:[\\/]|^\\\\/i.test(path) || (path.includes('\\') && !path.includes('/'));
}

/** Where a page was read, with the port of a local one; a query names no host and stays itself. */
function host(address: string): string {
  try {
    return new URL(address).host || address;
  } catch {
    return address;
  }
}
