/** Files an agent asks to read or to change: what they are called, and the change it would make. */
import { asks, type Question } from './approval';

const names = [
  asks('a file goes by its name, with the whole path under it', {
    tool: 'Read',
    tool_kind: 'read',
    title: '/etc/hosts',
    input: { file_path: '/etc/hosts' },
  }),
  asks('a file goes by the name its input has, where the title is the name of the tool', {
    tool: 'NotebookEdit',
    tool_kind: 'edit',
    title: 'NotebookEdit',
    input: { new_source: 'print(1)', notebook_path: '/w/plot.ipynb' },
  }),
  asks('a file goes by the name its input has, where the title is a sentence', {
    tool: 'NotebookEdit',
    tool_kind: 'edit',
    title: 'Claude wants to edit plot.ipynb in dev/lab',
    input: { notebook_path: '/w/plot.ipynb' },
  }),
  asks('a file that is called like a count is one file', {
    tool: 'Read',
    tool_kind: 'read',
    title: 'notes +2 more',
    input: { file_path: '/w/notes +2 more' },
  }),
  asks('a file with nothing more to its path has no line under it', { tool: 'read_file', tool_kind: 'read', title: 'Makefile' }),
];

const A_LINE = '@@ -0,0 +1 @@\n+x\n';
const patchOf = (path: string) => ({ path, additions: 1, deletions: 0, patch: A_LINE });
const PATCH = { tool: 'apply_patch', tool_kind: 'edit' } as const;
const CODEX = { who: 'Codex' };

const several = [
  asks('three files, of which the request names the first', { ...PATCH, title: 'src/a.py +2 more', diff: patchOf('src/a.py') }, CODEX),
  asks(
    'three files, with the reason as the title',
    { ...PATCH, title: 'src/a.py +2 more', reason: 'Freeze the clock', diff: patchOf('src/a.py') },
    CODEX,
  ),
  asks(
    'three files without a change to draw, with the reason as the title',
    { ...PATCH, title: 'src/a.py +2 more', input: { grant_root: '', reason: 'Freeze the clock' } },
    CODEX,
  ),
  asks('three files without a change to draw', { ...PATCH, title: 'src/a.py +2 more' }, CODEX),
  asks('one file, and the change to it', { ...PATCH, title: 'src/a.py', diff: patchOf('src/a.py') }, CODEX),
];

const EDIT = { tool: 'Edit', tool_kind: 'edit', title: 'tokens.py' } as const;
const TOKENS = '/Users/me/dev/gateway/auth/tokens.py';

const changes = [
  asks('the change is drawn from the input of an agent that sends no patch', {
    ...EDIT,
    input: { file_path: TOKENS, new_string: 'a = 2', old_string: 'a = 1' },
  }),
  asks("the device's own patch goes before what the input says", {
    ...EDIT,
    input: { file_path: TOKENS, new_string: 'y', old_string: 'x' },
    diff: patchOf('auth/tokens.py'),
  }),
  asks('a new file is drawn whole', {
    tool: 'Write',
    tool_kind: 'write',
    title: 'a.txt',
    input: { content: 'one\ntwo\n', file_path: '/w/a.txt' },
  }),
  asks('there is no change to draw where the words of it did not arrive', {
    ...EDIT,
    input: { file_path: TOKENS, old_string: 'a = 1' },
  }),
  asks('a patch the device cut', { ...EDIT, input: { file_path: TOKENS }, diff: { ...patchOf('auth/tokens.py'), patch_truncated: true } }),
  asks('a patch the device left out altogether', {
    ...EDIT,
    input: { file_path: TOKENS },
    diff: { path: 'auth/tokens.py', additions: 4, deletions: 2, patch_truncated: true },
  }),
  asks('an input the device cut makes a change that was cut', {
    ...EDIT,
    input: { file_path: TOKENS, new_string: 'a = 2', old_string: 'a = 1\n…[truncated]' },
    input_truncated: true,
  }),
];

export const ofFiles: readonly Question[] = [...names, ...several, ...changes];
