/** Which pieces of code in a sentence are files. A wrong chip is worse than a plain word. */
import { describe, expect, it } from 'vitest';
import { codeLabel } from '../src/features/chat/codeLanguage';
import { filePath, filePathsIn } from '../src/features/chat/filePath';
import { shortPath } from '../src/features/chat/shortPath';

const list = (text: string): string[] => text.trim().split(/\n/).map((line) => line.trim());

describe('a file', () => {
  it.each(
    list(`
      conftest.py
      auth/session.py
      ./web/src/App.tsx
      ../shared/tokens.css
      ~/dev/gateway/pyproject.toml
      /etc/nginx/nginx.conf
      C:\\Users\\me\\app\\Program.cs
      src\\lib\\steps.ts
      package.json
      package-lock.json
      vite.config.ts
      index.d.ts
      README.md
      Dockerfile
      deploy/Makefile
      go.mod
      Cargo.lock
      .env
      .env.local
      .gitignore
      app/(shop)/[slug]/page.tsx
      @types/node/index.d.ts
      node_modules/.bin/vite.js
      logs/app.log
      .github/workflows/ci.yml
      gateway/include/link.h
      报告/总结.md
    `),
  )('is %s', (text) => {
    expect(filePath(text)).toEqual({ path: text, line: '' });
  });

  it('may say which line it points at', () => {
    for (const line of [':42', ':42:7', ':42-50', '#L42', '#L42-L50']) {
      expect(filePath(`auth/session.py${line}`)).toEqual({ path: 'auth/session.py', line });
    }
  });
});

describe('not a file', () => {
  it.each(
    list(`
      process.env
      process.env.HOME
      user.name
      Array.from
      refresh_token()
      res.json()
      res.json
      req.body
      this.html
      console.log
      app.log
      logger.map
      Node.js
      Next.js
      Vue.js
      example.com
      docs.pytest.org
      https://example.com/docs/index.html
      example.com/docs/index.html
      docs.rs
      v1.2.3
      1.2.3
      3.14
      10.0.0.1:8080
      localhost:5173
      npm test
      npm run build
      git add auth/session.py
      **/*.ts
      src/**/*.tsx
      *.md
      --config=vite.config.ts
      and/or
      feature/login
      web/src
      src/
      a = b.py
      "session.py"
      e.g.
      true
      :42
    `),
  )('is %s', (text) => {
    expect(filePath(text)).toBeNull();
  });

  it('is nothing at all', () => {
    expect(filePath('')).toBeNull();
  });
});

describe('the files of a reply', () => {
  it('are every one it names in code marks', () => {
    expect(filePathsIn('Edited `web/index.ts:3` and `gateway/index.ts`, ran `npm test`. ``a``')).toEqual([
      'web/index.ts',
      'gateway/index.ts',
    ]);
  });

  it('of one name go by as much of their folders as tells them apart', () => {
    const files = ['web/src/index.ts', 'gateway/src/index.ts', 'web/src/App.tsx'];
    expect(files.map((path) => shortPath(path, files))).toEqual(['web/src/index.ts', 'gateway/src/index.ts', 'App.tsx']);
    expect(shortPath('index.ts', ['index.ts', 'web/index.ts'])).toBe('index.ts');
    expect(shortPath('web/index.ts', ['index.ts', 'web/index.ts'])).toBe('web/index.ts');
    expect(shortPath('web/a.ts', ['web/a.ts', 'web/a.ts'])).toBe('a.ts');
  });
});

describe('the heading of a fenced block', () => {
  it('names the language', () => {
    expect(codeLabel('py').language).toEqual({ name: 'Python', extension: 'py' });
    expect(codeLabel('typescript').language?.name).toBe('TypeScript');
    expect(codeLabel('zig').language).toEqual({ name: 'zig', extension: 'zig' });
  });

  it('has nothing to say of plain text', () => {
    expect(codeLabel('')).toEqual({ file: undefined, language: undefined });
    expect(codeLabel('text').language).toBeUndefined();
  });

  it('names the file, in the ways that has been written', () => {
    for (const [info, meta] of [
      ['ts', 'src/auth/session.ts'],
      ['ts', 'title="src/auth/session.ts"'],
      ['ts', "file='src/auth/session.ts' {1,3}"],
      ['ts', 'filename=src/auth/session.ts'],
      ['ts:src/auth/session.ts', ''],
      ['12:40:src/auth/session.ts', ''],
      ['src/auth/session.ts', ''],
    ] as const) {
      expect(codeLabel(info, meta).file).toBe('src/auth/session.ts');
    }
    expect(codeLabel('js', '{1,3} showLineNumbers').file).toBeUndefined();
  });
});
