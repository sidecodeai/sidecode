/** A step in few words: its kind, what it was done to, and what is being done to that now. */
import { ask } from '../cases';
import { nowPhrase, stepKind, stepObject, type StepKind } from '../../../src/lib/steps';
import type { ToolKind } from '../../../src/protocol/types';
import { words } from '../bothLanguages';

const TOOL_KINDS: ToolKind[] = ['shell', 'read', 'edit', 'write', 'search', 'web', 'subagent', 'todo', 'mcp', 'other'];

export const stepKinds = ask(
  [
    ...TOOL_KINDS.map((toolKind) => ({ name: toolKind, toolKind })),
    { name: 'a kind nobody here has heard of', toolKind: 'telepathy' },
    { name: 'no kind at all', toolKind: undefined },
  ],
  ({ toolKind }) => ({ kind: stepKind(toolKind) }),
);

interface Titled {
  readonly name: string;
  readonly kind: StepKind;
  readonly title: string;
  readonly tool?: string;
}

const titled = (kind: StepKind, titles: [name: string, title: string][]): Titled[] =>
  titles.map(([name, title]) => ({ name, kind, title }));

export const stepObjects = ask<Titled>(
  [
    ...titled('read', [
      ['a file in its folders', 'rc_gateway/auth/tokens.py'],
      ['a file by its name alone', 'tokens.py'],
      ['a Windows path', 'C:\\Users\\me\\orbit\\src\\main.ts'],
      ['a Windows path with both kinds of slashes', 'C:\\Users/me\\orbit/main.ts'],
      ['a title that is a sentence with slashes in it', '4 files in tests/ and auth/'],
    ]),
    ...titled('edit', [
      ['a path with spaces in it', '/Users/me/My Files/read me.md'],
      ['a Windows path from the project on', 'src\\main.ts'],
      ['a file on a Windows share', '\\\\nas\\share\\main.ts'],
      ['a backslash in the name of a Unix file', '/srv/odd\\name.ts'],
      ['the root of all folders', '/'],
    ]),
    ...titled('write', [['a path that ends in a slash', '~/dev/orbit/docs/']]),
    ...titled('shell', [
      ['a command', 'pytest -k refresh'],
      ['a command after a change of folder', 'cd ~/dev/orbit && pytest -k refresh'],
      ['a command after a change to a quoted folder', 'cd "my project"&&npm test'],
      ['a command after a change to a folder with an escaped space', 'cd My\\ Project && npm test'],
      ['a command after two changes of folder', 'cd a && cd b && make'],
      ['a command with a change of folder behind it', 'npm test && cd ..'],
      ['a command that begins with the letters cd', 'cdk deploy && ls'],
      ['nothing but a change of folder', 'cd web'],
      ['a change of folder that was cut', 'cd web &&'],
      ['two changes of folder and nothing else', 'cd a && cd b'],
      ['the first line of a loop', 'for f in *.py; do\n  echo $f\ndone'],
      ['the first line with anything on it', '\n\nnpm ci\nnpm test'],
      ['a line without the backslash that continues it', 'docker run \\\n  -it orbit'],
      ['a command on the line after the change of folder', 'cd web && \\\n  npm test'],
      ['no command at all', ''],
    ]),
    ...titled('web', [
      ['the host of a page', 'https://peps.python.org/pep-0418/'],
      ['a page of this computer, with its port', 'http://localhost:3000/api?x=1'],
      ['an address with a name and a password in it', 'https://me:secret@example.com/x'],
      ['a query that looks like an address', 'site:python.org monotonic clock'],
      ['a query', 'vite 6 breaking changes'],
    ]),
    ...titled('search', [['a pattern and where it was looked for', 'REFRESH_WINDOW in rc_gateway/auth']]),
    ...titled('subagent', [['what a sub-agent is asked for', 'Audit clock handling']]),
    { name: 'the tool, where the title says nothing', kind: 'tool', title: '', tool: 'mcp__linear__create_issue' },
    { name: 'the tool, where the title is blank', kind: 'read', title: '  ', tool: 'Read' },
  ],
  ({ kind, title, tool }) => ({ object: stepObject(kind, title, tool) }),
);

const DONE_TO: [StepKind, string][] = [
  ['shell', 'pytest'],
  ['read', 'session.py'],
  ['edit', 'tokens.py'],
  ['write', 'CHANGELOG.md'],
  ['search', 'verify_token'],
  ['web', 'docs.astral.sh'],
  ['tool', 'get_issue'],
  ['subagent', 'Audit clock handling'],
];

export const nowPhrases = ask(
  [
    ...DONE_TO.map(([kind, object]) => ({ name: kind, kind, object })),
    { name: 'a to-do list, which is never named', kind: 'todo' as const, object: 'ignored' },
    { name: 'a file nobody named', kind: 'read' as const, object: '' },
  ],
  ({ kind, object }) => ({ phrase: words(() => nowPhrase(kind, object)) }),
);
