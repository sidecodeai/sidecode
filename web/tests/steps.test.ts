/** What a step is called on a short line: its kind, what it was done to, and what is being done now. */
import { afterEach, describe, expect, it } from 'vitest';
import { nowPhrase, stepKind, stepObject } from '../src/lib/steps';
import { useSettings } from '../src/stores/settings';
import type { ToolKind } from '../src/protocol/types';

afterEach(() => useSettings.setState({ language: 'en' }));

describe('the kind of a step', () => {
  it('is the tool kind, and just a tool for what has no words of its own', () => {
    for (const kind of ['shell', 'read', 'edit', 'write', 'search', 'web', 'subagent', 'todo'] as const) {
      expect(stepKind(kind)).toBe(kind);
    }
    expect(stepKind('mcp')).toBe('tool');
    expect(stepKind('other')).toBe('tool');
    expect(stepKind(undefined)).toBe('tool');
    expect(stepKind('telepathy' as ToolKind)).toBe('tool');
  });
});

describe('what a step was done to', () => {
  it('is the name of a file, without its folders', () => {
    expect(stepObject('read', 'rc_gateway/auth/tokens.py')).toBe('tokens.py');
    expect(stepObject('edit', 'tokens.py')).toBe('tokens.py');
    expect(stepObject('write', '~/dev/orbit/docs/')).toBe('docs');
    expect(stepObject('edit', '/Users/me/My Files/read me.md')).toBe('read me.md');
  });

  it('reads a Windows path the same way, and leaves a backslash in a Unix name alone', () => {
    expect(stepObject('read', 'C:\\Users\\me\\orbit\\src\\main.ts')).toBe('main.ts');
    expect(stepObject('read', 'C:\\Users/me\\orbit/main.ts')).toBe('main.ts');
    expect(stepObject('edit', 'src\\main.ts')).toBe('main.ts');
    expect(stepObject('edit', '\\\\nas\\share\\main.ts')).toBe('main.ts');
    expect(stepObject('edit', '/srv/odd\\name.ts')).toBe('odd\\name.ts');
  });

  it('keeps a title that is a sentence rather than a path', () => {
    expect(stepObject('read', '4 files in tests/ and auth/')).toBe('4 files in tests/ and auth/');
    expect(stepObject('edit', '/')).toBe('/');
  });

  it('is the command, without the folder it was run from', () => {
    expect(stepObject('shell', 'pytest -k refresh')).toBe('pytest -k refresh');
    expect(stepObject('shell', 'cd ~/dev/orbit && pytest -k refresh')).toBe('pytest -k refresh');
    expect(stepObject('shell', 'cd "my project"&&npm test')).toBe('npm test');
    expect(stepObject('shell', 'cd My\\ Project && npm test')).toBe('npm test');
    expect(stepObject('shell', 'cd a && cd b && make')).toBe('make');
    expect(stepObject('shell', 'npm test && cd ..')).toBe('npm test && cd ..');
    expect(stepObject('shell', 'cdk deploy && ls')).toBe('cdk deploy && ls');
  });

  it('keeps a command that is only a change of folder', () => {
    expect(stepObject('shell', 'cd web')).toBe('cd web');
    expect(stepObject('shell', 'cd web &&')).toBe('cd web &&');
    expect(stepObject('shell', 'cd a && cd b')).toBe('cd b');
  });

  it('is the first line of a command of several', () => {
    expect(stepObject('shell', 'for f in *.py; do\n  echo $f\ndone')).toBe('for f in *.py; do');
    expect(stepObject('shell', '\n\nnpm ci\nnpm test')).toBe('npm ci');
    expect(stepObject('shell', 'docker run \\\n  -it orbit')).toBe('docker run');
    expect(stepObject('shell', 'cd web && \\\n  npm test')).toBe('npm test');
  });

  it('is the host of a page, with the port of a local one, and a query as it was asked', () => {
    expect(stepObject('web', 'https://peps.python.org/pep-0418/')).toBe('peps.python.org');
    expect(stepObject('web', 'http://localhost:3000/api?x=1')).toBe('localhost:3000');
    expect(stepObject('web', 'https://me:secret@example.com/x')).toBe('example.com');
    expect(stepObject('web', 'site:python.org monotonic clock')).toBe('site:python.org monotonic clock');
    expect(stepObject('web', 'vite 6 breaking changes')).toBe('vite 6 breaking changes');
  });

  it('is the title of anything else, and the name of the tool where there is no title', () => {
    expect(stepObject('search', 'REFRESH_WINDOW in rc_gateway/auth')).toBe('REFRESH_WINDOW in rc_gateway/auth');
    expect(stepObject('subagent', 'Audit clock handling')).toBe('Audit clock handling');
    expect(stepObject('tool', '', 'mcp__linear__create_issue')).toBe('mcp__linear__create_issue');
    expect(stepObject('read', '  ', 'Read')).toBe('Read');
    expect(stepObject('shell', '')).toBe('');
  });
});

describe('what an agent is doing now', () => {
  it('names the step in the interface language and leaves its object alone', () => {
    expect(nowPhrase('shell', 'pytest')).toBe('Running pytest');
    expect(nowPhrase('todo', 'ignored')).toBe('Updating its to-dos');
    useSettings.setState({ language: 'zh-Hans' });
    expect(nowPhrase('shell', 'pytest')).toBe('正在跑 pytest');
    expect(nowPhrase('subagent', 'Audit clock handling')).toBe('正在派子 Agent 做 Audit clock handling');
    expect(nowPhrase('todo', '')).toBe('正在更新待办');
  });

  it('leaves no space behind when there is nothing to name', () => {
    expect(nowPhrase('read', '')).toBe('Reading');
  });
});
