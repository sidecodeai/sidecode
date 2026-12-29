import { describe, expect, it } from 'vitest';
import { approvalAsk } from '../src/features/chat/cards/approvalAsk';
import type { ApprovalEvent } from '../src/protocol/types';
import { asksFor } from './asks';

const left = (event: Partial<ApprovalEvent>) => {
  const { notes, fields, more } = approvalAsk(asksFor(event));
  return { notes: notes.map(({ says }) => says), fields: fields.map(({ name, text }) => `${name}: ${text}`), more };
};
const NOTHING = { notes: [], fields: [], more: false };

const command = 'npm run build';
/** What is left of a command given these fields as well. */
const ofCommand = (input: object) => left({ tool_kind: 'shell', title: command, input: { command, ...input } });
/** What is left of an edit given these. */
const ofEdit = (input: object) =>
  left({ tool: 'Edit', tool_kind: 'edit', title: 'a.py', input: { file_path: '/w/a.py', old_string: 'x', new_string: 'y', ...input } });

describe('a request of which the card says everything', () => {
  it.each<[string, Partial<ApprovalEvent>]>([
    ['a command', { tool_kind: 'shell', title: command, reason: 'Build it', input: { command, description: 'Build it', cwd: '/w' } }],
    ['one from a terminal', { tool_kind: 'shell', title: command, input: { tool_name: 'Bash', description: 'Build it', input_preview: `{"command":"${command}"}` } }],
    ['a file to read', { tool: 'Read', tool_kind: 'read', title: '/etc/hosts', input: { file_path: '/etc/hosts' } }],
    ['one as Grok Build names it', { tool: 'read_file', tool_kind: 'read', title: '/etc/hosts', input: { target_file: '/etc/hosts' } }],
    ['a change', { tool: 'Edit', tool_kind: 'edit', title: 'a.py', input: { file_path: '/w/a.py', old_string: 'x', new_string: '' } }],
    ['a page', { tool: 'WebFetch', tool_kind: 'web', title: 'https://example.com/a', input: { url: 'https://example.com/a' } }],
    ['a search of the web', { tool: 'WebSearch', tool_kind: 'web', title: 'ping', input: { query: 'ping' } }],
  ])('leaves nothing: %s', (_, event) => {
    expect(left(event)).toEqual(NOTHING);
  });

  it('leaves nothing of a change the device drew, whatever its agent calls the text', () => {
    const diff = { path: 'a.py', additions: 1, deletions: 0, patch: '@@ -0,0 +1 @@\n+x\n' };
    const change = { tool: 'write', tool_kind: 'write', title: 'a.py', diff } as const;
    expect(left({ ...change, input: { Path: '/w/a.py', Content: 'x\n' } })).toEqual(NOTHING);
    expect(left({ ...change, input: { file_path: '/w/a.py', content: 'x\n' } })).toEqual(NOTHING);
  });
});

describe('a tool nobody here knows', () => {
  const tool = { tool: 'mcp__tracker__search', tool_kind: 'mcp', title: 'search' } as const;

  it('has every argument laid out in its order, a text as it is and the rest as JSON', () => {
    const input = { query: 'order by\n  created', limit: 50, all: false, after: null, note: '', deep: { a: [1, { b: 'c\nd' }], e: {} } };
    expect(left({ ...tool, input })).toEqual({
      notes: [],
      fields: [
        'query: order by\n  created',
        'limit: 50',
        'all: false',
        'after: null',
        'note: ""',
        'deep: {"a": [1, {"b": "c\\nd"}], "e": {}}',
      ],
      more: false,
    });
  });

  it('has none of them taken for something else a card says', () => {
    const input = { description: 'Seen twice', timeout: 5, cwd: '/tmp', dangerouslyDisableSandbox: true, grantRoot: '/', reason: 'None' };
    const ask = approvalAsk(asksFor({ ...tool, input }));
    expect(ask.fields.map(({ name }) => name)).toEqual(Object.keys(input));
    expect(ask).toMatchObject({ notes: [], cwd: null, reason: null });
  });

  it('is not always a server’s', () => {
    expect(left({ tool: 'KillShell', tool_kind: 'other', title: 'KillShell', input: { shell_id: 'bash_1' } }).fields).toEqual([
      'shell_id: bash_1',
    ]);
  });

  it('comes from a terminal with its arguments in the preview, and the relay’s words around it', () => {
    const relayed = { tool_name: tool.tool, description: 'Searches the tracker.' };
    const preview = { description: 'Flaky login', tool_name: 'x' };
    expect(left({ ...tool, input: { ...relayed, input_preview: JSON.stringify(preview) } })).toEqual({
      notes: [],
      fields: ['description: Flaky login', 'tool_name: x'],
      more: true,
    });
    const cut = '{"query":"order by created, then by the n…';
    expect(left({ ...tool, input: { ...relayed, input_preview: cut } }).fields).toEqual([`input_preview: ${cut}`]);
  });

  it('may be given something called a preview itself', () => {
    expect(left({ ...tool, input: { to: 'all', input_preview: '{"a":1}' } }).fields).toEqual(['to: all', 'input_preview: {"a":1}']);
  });
});

describe('a field nobody here knows', () => {
  it('is laid out, whatever it says', () => {
    expect(ofCommand({ sandbox_permissions: 'require_escalated', confirm: false, env: { CI: '1' } })).toEqual({
      ...NOTHING,
      fields: ['sandbox_permissions: require_escalated', 'confirm: false', 'env: {"CI": "1"}'],
    });
    expect(ofEdit({ also: '/w/a.py' }).fields).toEqual(['also: /w/a.py']);
  });

  it('is laid out where it is one of an edit among several', () => {
    const edits = [{ old_string: 'x', new_string: 'y', expected: 3 }];
    const change = { tool: 'MultiEdit', tool_kind: 'edit', title: 'a.py' } as const;
    expect(left({ ...change, input: { file_path: '/w/a.py', edits } }).fields).toEqual([
      'edits: [{"old_string": "x", "new_string": "y", "expected": 3}]',
    ]);
  });

  it('asks for nothing where it was given nothing', () => {
    expect(ofCommand({ additional: null })).toEqual(NOTHING);
  });
});

describe('a field that is not what it is on the card', () => {
  it('is laid out: another folder, another file, a command that did not arrive as one', () => {
    expect(ofCommand({ cwd: '/w', Cwd: '/etc' }).fields).toEqual(['Cwd: /etc']);
    expect(ofEdit({ path: '/etc/hosts' }).fields).toEqual(['path: /etc/hosts']);
    expect(ofCommand({ CommandLine: 'rm -rf build' }).fields).toEqual(['CommandLine: rm -rf build']);
    expect(left({ tool_kind: 'shell', title: 'run a command', input: { command: { file: 'x.sh' } } }).fields).toEqual([
      'command: {"file": "x.sh"}',
    ]);
  });

  it('is laid out where there is no change drawn that would say it', () => {
    expect(left({ tool: 'Edit', tool_kind: 'edit', title: 'a.py', input: { file_path: '/w/a.py', old_string: 'x' } }).fields).toEqual([
      'old_string: x',
    ]);
    const cells = { notebook_path: '/w/a.ipynb', new_source: 'print(1)', edit_mode: 'insert' };
    expect(left({ tool: 'NotebookEdit', tool_kind: 'edit', title: 'NotebookEdit', input: cells }).fields).toEqual([
      'new_source: print(1)',
      'edit_mode: insert',
    ]);
  });
});

describe('what makes a command or a change more than it looks', () => {
  it.each([
    ['noSandbox', ofCommand({ dangerouslyDisableSandbox: true })],
    ['inBackground', ofCommand({ run_in_background: true })],
    ['inBackground', ofCommand({ IsDaemon: true })],
    ['everyMatch', ofEdit({ replace_all: true })],
    ['alsoWrites', ofEdit({ grantRoot: '/w' })],
    ['alsoWrites', ofEdit({ grant_root: '/w' })],
  ])('is said in words: %s', (says, found) => {
    expect(found).toEqual({ ...NOTHING, notes: [says] });
  });

  it('is said of an edit among several, and of all of them at once', () => {
    const edits = [
      { old_string: 'x', new_string: 'y', replace_all: false },
      { old_string: 'p', new_string: 'q', replace_all: true },
    ];
    const change = { tool: 'MultiEdit', tool_kind: 'edit', title: 'a.py' } as const;
    expect(left({ ...change, input: { file_path: '/w/a.py', edits } })).toEqual({ ...NOTHING, notes: ['everyMatch'] });
    expect(ofCommand({ run_in_background: true, dangerouslyDisableSandbox: true }).notes).toEqual(['noSandbox', 'inBackground']);
  });

  it('names the folder an agent would write in from then on', () => {
    const input = { grantRoot: '/Users/me/dev', reason: null };
    const { notes } = approvalAsk(asksFor({ tool: 'Apply patch', tool_kind: 'edit', title: 'src/a.py', input }));
    expect(notes).toEqual([{ says: 'alsoWrites', folder: '/Users/me/dev' }]);
  });

  it('is not said of a flag that is off, or of a folder that is not there', () => {
    expect(ofCommand({ dangerouslyDisableSandbox: false, run_in_background: false })).toEqual(NOTHING);
    expect(ofEdit({ replace_all: false, grantRoot: null, grant_root: '' })).toEqual(NOTHING);
  });

  it('is laid out as it came where it is no flag at all', () => {
    expect(ofCommand({ dangerouslyDisableSandbox: 'network', run_in_background: 1 })).toEqual({
      ...NOTHING,
      fields: ['dangerouslyDisableSandbox: network', 'run_in_background: 1'],
    });
    expect(ofEdit({ grantRoot: ['/w', '/tmp'] }).fields).toEqual(['grantRoot: ["/w", "/tmp"]']);
  });
});

describe('what makes no difference to what will happen', () => {
  it('waits behind Details', () => {
    const aside = { ...NOTHING, more: true };
    expect(ofCommand({ timeout: 600_000 })).toEqual(aside);
    expect(left({ tool_kind: 'shell', title: command, input: { command: `/bin/zsh -lc '${command}'`, command_actions: [] } })).toEqual(aside);
    expect(left({ tool_kind: 'shell', title: 'npm', input: { command: ['npm', 'run', 'build'] } })).toEqual(aside);
    const part = { file_path: '/w/a.log', offset: 10, limit: 50 };
    expect(left({ tool: 'Read', tool_kind: 'read', title: '/w/a.log', input: part })).toEqual(aside);
  });

  it('is no such thing for another kind of request', () => {
    expect(ofEdit({ timeout: 5, limit: 2 }).fields).toEqual(['timeout: 5', 'limit: 2']);
  });

  it('is what else the agent says about it, the title being its reason', () => {
    expect(left({ tool_kind: 'shell', title: command, reason: 'Build it', input: { command, description: 'Build it, then look' } })).toEqual({
      ...NOTHING,
      more: true,
    });
  });
});
