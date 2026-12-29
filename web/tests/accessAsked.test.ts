import { afterEach, describe, expect, it } from 'vitest';
import { grantsIn, grantWords } from '../src/features/chat/cards/accessAsked';
import { approvalAsk } from '../src/features/chat/cards/approvalAsk';
import { useSettings } from '../src/stores/settings';
import { asksFor } from './asks';

afterEach(() => useSettings.setState({ language: 'en' }));

/** The permissions in words, one by one; null where they have to be shown as they came. */
const inWords = (permissions: unknown) => grantsIn(permissions)?.map(grantWords) ?? null;
const entry = (path: object, access = 'write') => ({ path, access });
const files = (entries: object[]) => ({ network: null, fileSystem: { read: null, write: null, entries } });

describe('the access Codex asks for', () => {
  it('is the network, and the folders it would read and write', () => {
    const permissions = { network: { enabled: true }, fileSystem: { read: ['/etc'], write: ['/Users/me/dev/shared'] } };
    expect(inWords(permissions)).toEqual(['use the network', 'read /etc', 'write to ~/dev/shared']);
    useSettings.setState({ language: 'zh-Hans' });
    expect(inWords(permissions)).toEqual(['访问网络', '读取 /etc', '写入 ~/dev/shared']);
  });

  it('has its paths stand apart from the Chinese before them, whatever they begin with', () => {
    useSettings.setState({ language: 'zh-Hans' });
    const entries = [
      entry({ type: 'glob_pattern', pattern: '文档/**' }, 'deny'),
      entry({ type: 'special', value: { kind: 'project_roots', subpath: '文档' } }),
      entry({ type: 'special', value: { kind: 'root' } }),
    ];
    expect(inWords(files(entries))).toEqual(['不碰 文档/**', '写入项目里的 文档', '写入这台电脑上的所有文件']);
  });

  it('is said once where the older and the newer list both have it', () => {
    const fileSystem = { read: null, write: ['/w'], entries: [entry({ type: 'path', path: '/w' }), entry({ type: 'path', path: '/w' }, 'read')] };
    expect(inWords({ fileSystem })).toEqual(['write to /w', 'read /w']);
  });

  it.each([
    [{ type: 'path', path: '/w/.git' }, 'deny', 'keep away from /w/.git'],
    [{ type: 'glob_pattern', pattern: '/w/**/*.env' }, 'deny', 'keep away from /w/**/*.env'],
    // Letters that mean something to what puts a path into its words.
    [{ type: 'path', path: '/w/{a}/$&' }, 'write', 'write to /w/{a}/$&'],
    [{ type: 'special', value: { kind: 'root' } }, 'write', 'write to every file on the computer'],
    [{ type: 'special', value: { kind: 'slash_tmp' } }, 'write', 'write to /tmp'],
    [{ type: 'special', value: { kind: 'tmpdir' } }, 'write', 'write to $TMPDIR'],
    [{ type: 'special', value: { kind: 'project_roots', subpath: null } }, 'read', 'read the project'],
    [{ type: 'special', value: { kind: 'project_roots', subpath: 'docs' } }, 'read', 'read docs in the project'],
  ])('has words for %j, %s', (path, access, words) => {
    expect(inWords(files([entry(path, access)]))).toEqual([words]);
  });

  it.each([
    ['nothing at all', {}],
    ['no object', 'everything'],
    ['a network that is off', { network: { enabled: false } }],
    ['a network that does not say', { network: { enabled: null } }],
    ['another kind of access', { network: { enabled: true }, macos: { automation: true } }],
    ['more about the network', { network: { enabled: true, hosts: ['example.com'] } }],
    ['more about the files', { fileSystem: { read: ['/etc'], write: null, globScanMaxDepth: 3 } }],
    ['a place nobody here knows', files([entry({ type: 'special', value: { kind: 'minimal' } })])],
    ['a path that is none', { fileSystem: { read: [7], write: null } }],
    ['a way of access nobody here knows', files([entry({ type: 'path', path: '/w' }, 'execute')])],
    ['more about an entry', files([{ ...entry({ type: 'path', path: '/w' }), until: 'tomorrow' }])],
  ])('is shown as it came where it holds %s', (_, permissions) => {
    expect(inWords(permissions)).toBeNull();
  });
});

describe('a request for it', () => {
  const permissions = { network: { enabled: true }, fileSystem: null };

  it('has the reason for its title, whichever way Codex is run', () => {
    const own = approvalAsk(
      asksFor({ tool: 'Permissions', tool_kind: 'other', title: 'To fetch the docs', input: { reason: 'To fetch the docs', permissions } }),
    );
    expect(own).toMatchObject({ kind: 'access', reason: 'To fetch the docs', grants: [{ access: 'network' }], fields: [], more: false });
    const shared = approvalAsk(
      asksFor({ tool: 'permissions', tool_kind: 'other', title: 'additional permissions', input: { reason: '', cwd: '/w', permissions } }),
    );
    expect(shared).toMatchObject({ kind: 'access', reason: null, cwd: '/w', fields: [], more: false });
  });

  it('has the whole of it laid out where a part has no words', () => {
    const ask = approvalAsk(
      asksFor({ tool: 'permissions', tool_kind: 'other', title: 'x', input: { permissions: { ...permissions, macos: { automation: true } } } }),
    );
    expect(ask).toMatchObject({ kind: 'access', grants: null });
    expect(ask.fields).toEqual([
      { name: 'permissions', text: '{"network": {"enabled": true}, "fileSystem": null, "macos": {"automation": true}}' },
    ]);
  });

  it('is none where a server has a tool of that name', () => {
    const ask = approvalAsk(asksFor({ tool: 'permissions', tool_kind: 'mcp', title: 'permissions', input: { permissions } }));
    expect(ask).toMatchObject({ kind: 'tool', grants: null });
  });
});
