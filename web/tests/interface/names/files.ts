/** Files by their names: the count behind a title, the badge, what is a file in a reply, and which of two. */
import { ask } from '../cases';
import { filePath, filePathsIn as namedIn } from '../../../src/features/chat/filePath';
import { shortPath } from '../../../src/features/chat/shortPath';
import { fileBadge } from '../../../src/lib/fileBadge';
import { andMore, filesNamed as namesOf, type Titled } from '../../../src/lib/filesNamed';
import type { StepKind } from '../../../src/lib/steps';
import { words } from '../bothLanguages';

interface Counted extends Titled {
  readonly name: string;
  readonly kind: StepKind;
}

/** A file whose own name ends like a count. */
const NOTES = 'docs/notes +2 more';

const COUNTED: Counted[] = [
  { name: 'three files', kind: 'read', title: 'src/a.py +2 more' },
  { name: 'two files', kind: 'write', title: 'a.py +1 more' },
  { name: 'many files, the first with a space in its name', kind: 'edit', title: 'My notes.md +12 more' },
  { name: 'one file', kind: 'read', title: 'a.py' },
  { name: 'no title', kind: 'read', title: '' },
  { name: 'a count of nothing', kind: 'read', title: '+2 more' },
  { name: 'a count without a space before it', kind: 'read', title: 'a.py+2 more' },
  { name: 'a count of none', kind: 'read', title: 'a.py +0 more' },
  { name: 'a sentence that counts files', kind: 'read', title: '4 files in tests/ and auth/' },
  { name: 'a command that ends like a count', kind: 'shell', title: 'plus +2 more' },
  { name: 'a query that ends like a count', kind: 'search', title: 'plus +2 more' },
  { name: 'a sub-agent whose task ends like a count', kind: 'subagent', title: 'plus +2 more' },
  { name: 'a name that goes on after what looks like a count', kind: 'read', title: `${NOTES}.md` },
  { name: 'a count behind a name that has one', kind: 'edit', title: `${NOTES} +1 more`, diff: { path: NOTES } },
  {
    name: 'one file, by the path the agent gave',
    kind: 'read',
    title: NOTES,
    input: { file_path: `/dev/orbit/${NOTES}` },
  },
  { name: 'one file, by the path of the change', kind: 'read', title: NOTES, diff: { path: NOTES } },
  {
    name: 'one file, by the command that read it',
    kind: 'read',
    title: NOTES,
    input: { command: `/bin/zsh -lc "cat '${NOTES}'"` },
  },
  {
    name: 'one file, by a command that escapes its spaces',
    kind: 'read',
    title: NOTES,
    input: { command: 'cat docs/notes\\ +2\\ more' },
  },
  { name: 'one file, by the words of a command', kind: 'read', title: NOTES, input: { command: ['cat', NOTES] } },
  {
    name: 'one file on Windows',
    kind: 'read',
    title: 'docs\\notes +2 more',
    input: { file_path: 'C:\\dev\\orbit\\docs\\notes +2 more' },
  },
  {
    name: 'three files, by a command that names each of them',
    kind: 'read',
    title: NOTES,
    input: { command: 'cat docs/notes docs/b.md docs/c.md' },
  },
];

export const filesNamed = ask(COUNTED, ({ kind, title, input, diff }) => {
  const { first, more } = namesOf(kind, { title, input, diff });
  return { first, more, text: words(() => andMore(first, more)) };
});

const listed = (text: string): string[] =>
  text
    .trim()
    .split('\n')
    .map((line) => line.trim());

const BADGED = listed(`
  session.py
  main.ts
  App.tsx
  vite.config.mjs
  package.json
  README.md
  chat.css
  index.html
  compose.yaml
  pyproject.toml
  install.sh
  main.go
  schema.sql
  icon.png
  Program.cs
  util.cpp
  link.h
  build.gradle.kts
  Localizable.xcstrings
  rc_gateway/auth/tokens.py
  C:\\dev\\orbit\\main.ts
  tokens.py:118
  tokens.py:118-140
  tokens.py#L118-L140
  .env
  .env.local
  .gitignore
  Dockerfile
  LICENSE
  配置
  Module.swiftinterface
  a.b.c.d
  x.123456
  no-extension
  a b.c d
  /
  ~
  ...
`);

export const fileBadges = ask(
  [...BADGED.map((file) => ({ name: file, file })), { name: 'no name at all', file: '' }],
  ({ file }) => ({ badge: fileBadge(file) }),
);

const FILES = listed(`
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
`);

const AT_A_LINE = [':42', ':42:7', ':42-50', '#L42', '#L42-L50'].map((line) => `auth/session.py${line}`);

const NO_FILES = listed(`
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
`);

export const filePaths = ask(
  [
    ...[...FILES, ...AT_A_LINE, ...NO_FILES].map((text) => ({ name: text, text })),
    { name: 'nothing between the marks', text: '' },
  ],
  ({ text }) => ({ file: filePath(text) ?? undefined }),
);

export const filePathsIn = ask(
  [
    {
      name: 'two files and a command',
      markdown: 'Edited `web/index.ts:3` and `gateway/index.ts`, ran `npm test`. ``a``',
    },
    { name: 'a file that is named twice', markdown: '`a.py` calls `b.py`, and `a.py` is new.' },
    { name: 'a space inside the marks', markdown: 'See ` a.py `.' },
    { name: 'a file without marks', markdown: 'See a.py and nothing else.' },
  ],
  ({ markdown }) => ({ paths: namedIn(markdown) }),
);

const INDEXES = ['web/src/index.ts', 'gateway/src/index.ts', 'web/src/App.tsx'];

export const shortPaths = ask(
  [
    { name: 'a name no other file has', path: 'web/src/App.tsx', among: INDEXES },
    { name: 'the first of two files of one name', path: 'web/src/index.ts', among: INDEXES },
    { name: 'the second of two files of one name', path: 'gateway/src/index.ts', among: INDEXES },
    { name: 'a file with no folder, beside one of its name', path: 'index.ts', among: ['index.ts', 'web/index.ts'] },
    { name: 'a file beside one of its name with no folder', path: 'web/index.ts', among: ['index.ts', 'web/index.ts'] },
    { name: 'a file that is named twice', path: 'web/a.ts', among: ['web/a.ts', 'web/a.ts'] },
    { name: 'a Windows path', path: 'web\\src\\index.ts', among: ['web\\src\\index.ts', 'gateway\\src\\index.ts'] },
  ],
  ({ path, among }) => ({ short: shortPath(path, among) }),
);
