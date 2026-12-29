/**
 * A73 — the words of a session's activity (PROTOCOL §4.4), cut the way the
 * gateway cuts them (`gateway/rc_gateway/activity/wording.py`): one line of at
 * most 120 characters that says what a step acts on and no more, a file by its
 * name, a web address by its host, a command nobody described by its first
 * line, out of the shell Codex hands it to. The gateway masks secrets in it as
 * well; nothing the mock plays holds one.
 */
import { bareCommand } from '../src/features/chat/cards/shellCommand';
import type { ToolKind } from '../src/protocol/types';

const MAX_CHARS = 120;

const FILE_KINDS: ReadonlySet<ToolKind> = new Set(['read', 'edit', 'write']);

const collapsed = (line: string): string => line.split(/\s+/).filter(Boolean).join(' ');

/** What every line goes through last: addresses down to their host, then the length. */
function finished(line: string): string {
  const short = line.replace(/\b[a-z][a-z0-9+.-]*:\/\/([^\s/?#"'<>`]+)[^\s"'<>`]*/gi, '$1');
  return short.length <= MAX_CHARS ? short : `${short.slice(0, MAX_CHARS - 1).trimEnd()}…`;
}

const opening = (text: string): string => text.split('\n').map(collapsed).find(Boolean) ?? '';

/** The first line of an approval's reason, a question or an error. */
export const firstLine = (text: string): string => finished(opening(text));

/** The last part of a path. A title that is a sentence with a slash in it stays whole. */
function fileName(title: string): string {
  const name = title.replace(/\/+$/, '').split('/').at(-1) ?? '';
  return name === '' || name.startsWith(' ') ? title : name;
}

/** What a tool call acts on, from the title the device gave it. */
export function stepText(kind: ToolKind, title: string): string {
  const line = opening(title);
  if (kind === 'shell') return finished(bareCommand(line).replace(/^(?:cd\s+\S+\s*(?:&&|;)\s*)+(?=\S)/, ''));
  if (FILE_KINDS.has(kind)) return finished(fileName(line));
  if (kind === 'search') return finished(line.replace(/(?<= in )\S*\/\S*$/, fileName));
  return finished(line);
}

const withoutMarks = (line: string): string =>
  line
    .replace(/^(?:>\s?|#{1,6}\s+|[-*+]\s+|\d{1,9}[.)]\s+)+/, '')
    .replace(/!?\[([^[\]]*)\]\([^()]*\)/g, '$1')
    .replace(/\*\*(\S(?:.*?\S)?)\*\*/g, '$1')
    .replace(/(?<![\w*])\*(\S(?:[^*]*\S)?)\*(?![\w*])/g, '$1')
    .replace(/`+([^`]+)`+/g, '$1')
    .trim();

/** The first line a reply says something in, without its Markdown. */
export function replyText(text: string): string {
  const prose = text.replace(/^```[\s\S]*?^```.*$/gm, '');
  for (const raw of prose.split('\n')) {
    const line = collapsed(raw);
    // A row of a table says little without the others, and a rule says nothing.
    if (line === '' || line.startsWith('|') || /^(?:[-*_=]\s*){2,}$/.test(line)) continue;
    const said = withoutMarks(line);
    if (said) return finished(said);
  }
  return '';
}
