import { describe, expect, it } from 'vitest';
import { approvalAsk } from '../src/features/chat/cards/approvalAsk';
import type { ApprovalEvent } from '../src/protocol/types';
import { asksFor } from './asks';

describe('a command', () => {
  it('is the whole of what will run, not the line the title cuts it to', () => {
    const command = 'cd web && npm ci \\\n  && npm test';
    const ask = approvalAsk(asksFor({ tool_kind: 'shell', title: 'cd web && npm ci \\', input: { command } }));
    expect(ask).toMatchObject({ kind: 'shell', command, object: 'npm ci', full: null, cut: false });
  });

  describe('of Codex, which hands it to a shell', () => {
    const asked = (call: string, more: Partial<ApprovalEvent> = {}) =>
      approvalAsk(
        asksFor({
          tool: 'shell',
          tool_kind: 'shell',
          title: call.split('\n')[0]!,
          input: { command: call, cwd: '/Users/me/dev/web' },
          ...more,
        }),
      );

    it('is read out of the call, and the call waits behind Details', () => {
      expect(asked("/bin/zsh -lc 'npm run typecheck'")).toMatchObject({
        command: 'npm run typecheck',
        object: 'npm run typecheck',
        cwd: '/Users/me/dev/web',
        fields: [],
        more: true,
      });
    });

    it('is read out of one the device cut, whose quote went with the end', () => {
      const command = 'npm ci\nnpm run typecheck\n…[truncated]';
      const cut = asked(`/bin/zsh -lc '${command}`, { input_truncated: true });
      expect(cut).toMatchObject({ command, object: 'npm ci', cut: true, fields: [], more: true });
      // Where the whole input went there is still the title.
      expect(asked("/bin/zsh -lc 'npm ci", { input: {}, input_truncated: true })).toMatchObject({ command: 'npm ci', cut: true });
    });

    it('is shown as it came where a shell would not run all of it, or nobody said that it was cut', () => {
      for (const call of ['/bin/zsh -lc npm run typecheck', "/bin/zsh -lc 'npm run typecheck"]) {
        expect(asked(call)).toMatchObject({ command: call, fields: [], more: false });
      }
      const unquoted = '/bin/zsh -lc npm run typecheck\n…[truncated]';
      expect(asked(unquoted, { input_truncated: true }).command).toBe(unquoted);
    });
  });

  it('is one however the agent files it, or spells it', () => {
    const grok = approvalAsk(asksFor({ tool: 'execute', tool_kind: 'other', title: 'Run', input: { command: 'ls -la' } }));
    expect(grok).toMatchObject({ kind: 'shell', command: 'ls -la', full: null });
    const antigravity = approvalAsk(
      asksFor({ tool_kind: 'shell', title: 'ls', input: { CommandLine: 'ls -la', Cwd: '/Users/me/dev/web' } }),
    );
    expect(antigravity).toMatchObject({ command: 'ls -la', cwd: '/Users/me/dev/web' });
    const words = approvalAsk(asksFor({ tool_kind: 'shell', title: 'x', input: { command: ['bash', '-lc', 'ls -la'] } }));
    expect(words.command).toBe('ls -la');
  });

  it('comes with the name of a tool nobody here knows for one that runs commands', () => {
    const ask = approvalAsk(
      asksFor({ tool: 'on_host', tool_kind: 'other', title: 'uptime', input: { command: 'uptime', host: 'db-1' } }),
    );
    expect(ask).toMatchObject({ kind: 'shell', command: 'uptime', full: 'on_host' });
  });

  it('is never made of the arguments of a server of tools', () => {
    const ask = approvalAsk(
      asksFor({ tool: 'mcp__box__run', tool_kind: 'mcp', title: 'run', input: { command: 'ls' } }),
    );
    expect(ask).toMatchObject({ kind: 'tool', command: null, object: 'run', full: 'mcp__box__run' });
  });

  it('comes from a terminal as the text its relay previews', () => {
    const relayed = { tool_name: 'Bash', description: 'Run the pairing tests' };
    const plain = approvalAsk(
      asksFor({ tool_kind: 'shell', title: 'pytest -k pairing', input: { ...relayed, input_preview: 'pytest -k pairing -q' } }),
    );
    expect(plain.command).toBe('pytest -k pairing -q');
    const json = approvalAsk(
      asksFor({ tool_kind: 'shell', title: 'pytest', input: { ...relayed, input_preview: '{"command":"pytest -q"}' } }),
    );
    expect(json.command).toBe('pytest -q');
  });

  it('is shown as far as it came when the relay cut its preview', () => {
    const preview = '{"command":"python - <<EOF\\nprint(1)';
    const ask = approvalAsk(
      asksFor({ tool_kind: 'shell', title: 'python - <<EOF', input: { tool_name: 'Bash', input_preview: preview } }),
    );
    expect(ask).toMatchObject({ command: preview, fields: [] });
  });

  it('is the title where the device sent no more than that', () => {
    expect(approvalAsk(asksFor({ tool_kind: 'shell', title: 'ls' })).command).toBe('ls');
  });
});

describe('a file', () => {
  it('goes by its name, with the whole path beside it', () => {
    const ask = approvalAsk(
      asksFor({ tool: 'Read', tool_kind: 'read', title: '/etc/hosts', input: { file_path: '/etc/hosts' } }),
    );
    expect(ask).toMatchObject({ kind: 'read', object: 'hosts', full: '/etc/hosts', diff: null });
  });

  it.each(['NotebookEdit', 'Claude wants to edit plot.ipynb in dev/lab'])(
    'goes by that name where the title is not one: %s',
    (title) => {
      const ask = approvalAsk(
        asksFor({ tool: 'NotebookEdit', tool_kind: 'edit', title, input: { notebook_path: '/w/plot.ipynb' } }),
      );
      expect(ask).toMatchObject({ object: 'plot.ipynb', full: '/w/plot.ipynb' });
    },
  );

  it('may be the first of several, which the request counts', () => {
    const diff = { path: 'src/a.py', additions: 1, deletions: 0, patch: '@@ -0,0 +1 @@\n+x\n' };
    const change = { tool: 'Apply patch', tool_kind: 'edit', diff } as const;
    expect(approvalAsk(asksFor({ ...change, title: 'src/a.py +2 more' }))).toMatchObject({
      object: 'a.py',
      others: 2,
      full: 'src/a.py',
    });
    expect(approvalAsk(asksFor({ ...change, title: 'src/a.py' }))).toMatchObject({ object: 'a.py', others: 0 });
  });

  it('may be called like a count itself', () => {
    const input = { file_path: '/w/notes +2 more' };
    expect(approvalAsk(asksFor({ tool: 'Read', tool_kind: 'read', title: 'notes +2 more', input }))).toMatchObject({
      object: 'notes +2 more',
      others: 0,
      full: '/w/notes +2 more',
    });
  });

  it("shows the device's own patch where it sent one", () => {
    const diff = { path: 'a.py', additions: 1, deletions: 0, patch: '@@ -0,0 +1 @@\n+x\n' };
    const ask = approvalAsk(
      asksFor({ tool: 'Edit', tool_kind: 'edit', title: 'a.py', input: { file_path: '/w/a.py' }, diff }),
    );
    expect(ask.diff).toBe(diff);
  });

  it('draws the change from the input of an agent that sends no patch', () => {
    const ask = approvalAsk(
      asksFor({
        tool: 'Edit',
        tool_kind: 'edit',
        title: 'a.py',
        input: { file_path: '/w/a.py', old_string: 'x', new_string: 'y' },
      }),
    );
    expect(ask.diff).toMatchObject({ path: '/w/a.py', additions: 1, deletions: 1 });
  });

  it('has no change to draw when the words of it did not arrive', () => {
    const ask = approvalAsk(
      asksFor({ tool: 'Edit', tool_kind: 'edit', title: 'a.py', input: { file_path: '/w/a.py', old_string: 'x' } }),
    );
    expect(ask.diff).toBeNull();
  });
});

describe('anything else', () => {
  it('opens a page by its host, and asks the web a question without one', () => {
    const url = 'https://docs.example.com/a?b=1';
    const page = approvalAsk(asksFor({ tool: 'WebFetch', tool_kind: 'web', title: url, input: { url } }));
    expect(page).toMatchObject({ kind: 'web', object: 'docs.example.com', full: url });
    const query = approvalAsk(
      asksFor({ tool: 'WebSearch', tool_kind: 'web', title: 'websocket ping', input: { query: 'websocket ping' } }),
    );
    expect(query).toMatchObject({ kind: 'search', object: 'websocket ping', full: null });
  });

  it('looks through files for the words it was given, and says apart where', () => {
    const input = { pattern: 'refresh_window', path: '/Users/me/dev/gateway' };
    const ask = approvalAsk(
      asksFor({ tool: 'Grep', tool_kind: 'search', title: 'refresh_window in /Users/me/dev/gateway', input }),
    );
    expect(ask).toMatchObject({ kind: 'search', object: 'refresh_window', full: null });
    expect(ask.fields).toEqual([{ name: 'path', text: '/Users/me/dev/gateway' }]);
  });

  it('names a tool, and what it is called with only where no argument says that', () => {
    const named = approvalAsk(asksFor({ tool: 'NewThing', title: 'the nightly build', input: { force: true } }));
    expect(named).toMatchObject({ kind: 'tool', object: 'NewThing', full: 'the nightly build' });
    const said = approvalAsk(asksFor({ tool: 'NewThing', title: 'the nightly build', input: { job: 'the nightly build\nall of it' } }));
    expect(said).toMatchObject({ object: 'NewThing', full: null });
  });

  it('is a tool when the device sent no kind at all', () => {
    expect(approvalAsk(asksFor({ tool: 'NewThing', title: 'x' })).kind).toBe('tool');
  });
});

describe('why the agent asks', () => {
  const command = 'uv run pytest -k pairing';
  const shell = { tool_kind: 'shell', title: command } as const;

  it('is what the device says it is', () => {
    const ask = approvalAsk(asksFor({ ...shell, reason: 'Run the pairing tests', input: { command, description: 'Other words' } }));
    expect(ask.reason).toBe('Run the pairing tests');
  });

  it('is read out of the input of a device that does not say it (before A73)', () => {
    const claude = approvalAsk(asksFor({ ...shell, input: { command, description: 'Run the\n  pairing tests' } }));
    expect(claude.reason).toBe('Run the pairing tests');
    const relayed = { tool_name: 'Bash', description: 'Run the pairing tests', input_preview: `{"command":"${command}"}` };
    expect(approvalAsk(asksFor({ ...shell, input: relayed })).reason).toBe('Run the pairing tests');
    const codex = asksFor({ tool: 'apply_patch', tool_kind: 'edit', title: 'src/a.py', input: { grant_root: '', reason: 'Freeze the clock' } });
    expect(approvalAsk(codex).reason).toBe('Freeze the clock');
  });

  it('is no longer than a device would make it', () => {
    const { reason, more } = approvalAsk(asksFor({ ...shell, input: { command, description: 'word '.repeat(300) } }));
    expect(reason).toHaveLength(200);
    expect(reason).toMatch(/^word word .*…$/);
    expect(more).toBe(true);
  });

  it.each([
    ['nobody wrote any', {}],
    ['Claude Code found no words for it', { description: 'Run shell command' }],
    ['it is the command over again', { description: command }],
    ['there is nothing in it', { description: ' ', reason: '' }],
  ])('is not there where %s', (_, words) => {
    expect(approvalAsk(asksFor({ ...shell, input: { command, ...words } })).reason).toBeNull();
  });

  it('is never an argument of a tool nobody here knows', () => {
    const input = { reason: 'Because', description: 'Seen twice today' };
    for (const tool_kind of ['mcp', 'other'] as const) {
      expect(approvalAsk(asksFor({ tool: 'mcp__tracker__open', tool_kind, title: 'open', input })).reason).toBeNull();
    }
  });
});

it('says when the device cut what it sent', () => {
  expect(approvalAsk(asksFor({ tool_kind: 'shell', title: 'x', input_truncated: true })).cut).toBe(true);
  const diff = { path: 'a', additions: 1, deletions: 0, patch: '+x', patch_truncated: true };
  expect(approvalAsk(asksFor({ tool: 'Edit', tool_kind: 'edit', title: 'a', diff })).cut).toBe(true);
});
