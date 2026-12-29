/**
 * What a fenced block of code says it is after its three marks: a language, and
 * for some agents the file as well, in one of the ways that has been written.
 */
import { filePath } from './filePath';

export interface CodeLabel {
  /** The file the code is from or goes to. */
  readonly file?: string;
  /** What to call the language, and an extension it is recognised by. */
  readonly language?: { readonly name: string; readonly extension: string };
}

const LANGUAGES: readonly (readonly [name: string, extension: string, ids: string])[] = [
  ['TypeScript', 'ts', 'ts typescript mts cts'],
  ['TSX', 'tsx', 'tsx'],
  ['JavaScript', 'js', 'js javascript mjs cjs node'],
  ['JSX', 'jsx', 'jsx'],
  ['Python', 'py', 'py python python3 pycon'],
  ['Shell', 'sh', 'sh bash zsh fish shell console shellsession shell-session terminal'],
  ['PowerShell', 'ps1', 'ps1 powershell pwsh'],
  ['JSON', 'json', 'json jsonc json5 jsonl'],
  ['YAML', 'yml', 'yaml yml'],
  ['TOML', 'toml', 'toml'],
  ['INI', 'ini', 'ini cfg conf properties dotenv env'],
  ['Markdown', 'md', 'md markdown mdx'],
  ['HTML', 'html', 'html htm xhtml'],
  ['XML', 'xml', 'xml svg plist'],
  ['CSS', 'css', 'css'],
  ['SCSS', 'scss', 'scss sass less'],
  ['SQL', 'sql', 'sql psql postgresql mysql sqlite'],
  ['Go', 'go', 'go golang'],
  ['Rust', 'rs', 'rs rust'],
  ['Java', 'java', 'java'],
  ['Kotlin', 'kt', 'kt kotlin kts'],
  ['Swift', 'swift', 'swift'],
  ['C', 'c', 'c h'],
  ['C++', 'cpp', 'cpp c++ cc cxx hpp'],
  ['C#', 'cs', 'cs csharp c#'],
  ['Ruby', 'rb', 'rb ruby'],
  ['PHP', 'php', 'php'],
  ['Diff', 'diff', 'diff patch'],
  ['Dockerfile', 'dockerfile', 'dockerfile docker'],
  ['Makefile', 'mk', 'makefile make mk'],
  ['GraphQL', 'graphql', 'graphql gql'],
  ['Protobuf', 'proto', 'proto protobuf'],
];

const byId = new Map(
  LANGUAGES.flatMap(([name, extension, ids]) => ids.split(' ').map((id) => [id, { name, extension }] as const)),
);

/** Fences of plain words, which have no language to name. */
const PLAIN = new Set(['', 'text', 'txt', 'plaintext', 'plain', 'output', 'log', 'none']);

/** "```ts src/a.ts", "```ts title="src/a.ts"", "```ts:src/a.ts", "```src/a.ts" and "```12:40:src/a.ts". */
export function codeLabel(info: string, meta = ''): CodeLabel {
  const quoted = /(?:title|file|filename|path)=(?:"([^"]+)"|'([^']+)'|(\S+))/.exec(meta);
  const file = quoted?.[1] ?? quoted?.[2] ?? quoted?.[3] ?? firstFile(meta.split(/\s+/)[0] ?? '', info);
  const id = info.split(':', 1)[0] ?? '';
  return { file, language: languageOf(id) };
}

const firstFile = (...candidates: string[]): string | undefined =>
  candidates.map((candidate) => candidate.replace(/^(?:\d+:\d+|[\w+#-]+):(?=.*\.)/, '')).find((text) => filePath(text));

function languageOf(id: string): CodeLabel['language'] {
  const lower = id.toLowerCase();
  if (PLAIN.has(lower) || /^\d+$/.test(lower)) return undefined;
  // One this app has no name for goes by its own.
  return byId.get(lower) ?? { name: id, extension: lower };
}
