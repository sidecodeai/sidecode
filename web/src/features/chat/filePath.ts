/**
 * Whether a piece of code in a sentence is a file and nothing else,
 * "auth/session.py" or "conftest.py:42". Agents put code marks around
 * everything, and a method, a host, a version and a setting have a dot in them
 * too. What is not surely a file is left as it is: a wrong chip is worse than a
 * plain word.
 */

const words = (list: string): ReadonlySet<string> => new Set(list.trim().split(/\s+/));

/** Extensions that hardly anything but a file's name ends in. */
const SURE = words(`
  ts tsx mts cts js jsx mjs cjs py pyi ipynb rb rs go java kt kts swift php cs cpp cxx hpp hxx mm
  scala clj erl exs hs lua dart zig sol vue svelte astro sql sh bash zsh fish ps1 bat
  html htm css scss sass less xml svg json jsonc json5 jsonl yaml yml toml ini cfg conf plist
  md mdx rst txt csv tsv pdf docx xlsx pptx proto graphql gql tf tfvars gradle cmake bazel
  png jpg jpeg gif webp avif ico heic mp3 mp4 wav mov zip tar gz tgz whl
  xcconfig xcstrings entitlements storyboard pbxproj csproj sln
`);

/** More that a file's name ends in once there is a folder before it: "app.log" alone can be a method. */
const SURE_IN_A_FOLDER = words(
  'c h m r d v ex el pl cc hh log lock map env key pem crt properties config example patch diff snap',
);

/** Files that go by their whole name. */
const NAMES = words(`
  makefile dockerfile gemfile rakefile procfile jenkinsfile justfile go.mod go.sum
  cargo.lock poetry.lock uv.lock yarn.lock gemfile.lock composer.lock podfile.lock flake.lock
  .gitignore .gitattributes .gitmodules .gitconfig .dockerignore .editorconfig .npmrc .nvmrc
  .prettierrc .eslintrc .zshrc .zprofile .bashrc .bash_profile .profile .vimrc
`);

/** Products and sites whose names end like a file's. */
const PRODUCTS = words(`
  node.js next.js vue.js nuxt.js three.js d3.js express.js react.js angular.js ember.js backbone.js
  chart.js alpine.js solid.js p5.js docs.rs bun.sh brew.sh
`);

/** "res.json" and "this.html": a field or a method of something code commonly has at hand. */
const MEMBER = /^(?:res|resp|response|req|request|r|c|ctx|body|this|self)\.(?:json|html|xml|sql|css|cfg|conf|txt)$/;

/** ":42", ":42:7", ":42-50", "#L42", "#L42-L50". */
const LINE = /(?::\d+(?::\d+)?(?:-\d+)?|#L\d+(?:-L?\d+)?)$/;

/** What no plain path has: a space, a glob, a quote, an assignment, a variable, a list, a call. */
const NOT_A_PATH = /[\s*?<>|"'`,;=&%$!{}]|:\/\/|^-|\)\.|\($/;

export interface FilePath {
  readonly path: string;
  /** The line it points at, as it was written, or nothing. */
  readonly line: string;
}

/** A path apart from the line it points at. */
export function pathAndLine(text: string): FilePath {
  const line = LINE.exec(text)?.[0] ?? '';
  return { path: text.slice(0, text.length - line.length), line };
}

export function filePath(text: string): FilePath | null {
  const { path, line } = pathAndLine(text);
  if (NOT_A_PATH.test(path)) return null;
  const parts = path.replace(/^[a-z]:(?=[\\/])/i, '').split(/[\\/]/);
  if (parts.some((part) => part.includes(':'))) return null;
  return isFile(parts) ? { path, line } : null;
}

function isFile(parts: readonly string[]): boolean {
  const name = (parts.at(-1) ?? '').toLowerCase();
  const extension = /[^.]\.([a-z0-9]+)$/.exec(name)?.[1] ?? '';
  const known = NAMES.has(name) || SURE.has(extension) || /^\.env(?:\.|$)/.test(name);
  if (parts.length === 1) return known && !PRODUCTS.has(name) && !MEMBER.test(name);
  return !isHost(parts[0] ?? '') && (known || SURE_IN_A_FOLDER.has(extension));
}

/** An address without its scheme begins with a host: "example.com/docs/index.html". */
const isHost = (part: string): boolean => /^[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}$/i.test(part);

/** Every file a reply names in its code marks, so that two of one name can be told apart. */
export function filePathsIn(markdown: string): string[] {
  const spans = [...markdown.matchAll(/`([^`\n]+)`/g)];
  return spans.flatMap(([, code = '']) => filePath(code.trim())?.path ?? []);
}
