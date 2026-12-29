import { describe, expect, it } from 'vitest';
import { fileBadge } from '../src/lib/fileBadge';

describe('the badge of a file', () => {
  it('is its extension, a shared one, or a sign that says it better', () => {
    const badges: Record<string, string> = {
      'session.py': 'PY',
      'main.ts': 'TS',
      'App.tsx': 'TS',
      'vite.config.mjs': 'JS',
      'package.json': '{}',
      'README.md': 'MD',
      'chat.css': '#',
      'index.html': '<>',
      'compose.yaml': 'YML',
      'pyproject.toml': '=',
      'install.sh': '$',
      'main.go': 'GO',
      'schema.sql': 'SQL',
      'icon.png': 'IMG',
    };
    for (const [name, badge] of Object.entries(badges)) expect(fileBadge(name)).toBe(badge);
  });

  it('reads a path, whichever way its slashes lean, and a line number after it', () => {
    expect(fileBadge('rc_gateway/auth/tokens.py')).toBe('PY');
    expect(fileBadge('C:\\dev\\orbit\\main.ts')).toBe('TS');
    expect(fileBadge('tokens.py:118')).toBe('PY');
    expect(fileBadge('tokens.py:118-140')).toBe('PY');
    expect(fileBadge('tokens.py#L118-L140')).toBe('PY');
  });

  it('knows a file of settings by the start of its name', () => {
    expect(fileBadge('.env')).toBe('=');
    expect(fileBadge('.env.local')).toBe('=');
  });

  it('is short and never empty for a name nobody listed', () => {
    expect(fileBadge('Dockerfile')).toBe('D');
    expect(fileBadge('LICENSE')).toBe('L');
    expect(fileBadge('配置')).toBe('配');
    expect(fileBadge('Module.swiftinterface')).toBe('SW');
    expect(fileBadge('.gitignore')).toBe('GI');
    expect(fileBadge('')).toBe('?');
    expect(fileBadge('...')).toBe('?');
    for (const name of ['a.b.c.d', 'x.123456', 'no-extension', '/', '~', 'a b.c d']) {
      expect(fileBadge(name)).toMatch(/^.{1,3}$/u);
    }
  });
});
