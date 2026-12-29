/**
 * The two or three letters a file is recognised by before its name is read, the
 * way an editor's file list marks it: "PY", "TS", "{}" for JSON, "#" for a style
 * sheet, "=" for a file of settings. An extension is its own badge; these are
 * the ones that share another's, or that a sign says better.
 */
import { baseName } from './format';

const SHARED: readonly (readonly [badge: string, extensions: string])[] = [
  ['TS', 'tsx mts cts'],
  ['JS', 'jsx mjs cjs'],
  ['PY', 'pyi pyw'],
  ['NB', 'ipynb'],
  ['KT', 'kts'],
  ['JV', 'java'],
  ['EX', 'exs'],
  ['C+', 'cc cpp cxx'],
  ['H', 'hpp hh hxx'],
  ['C#', 'cs'],
  ['PB', 'proto'],
  ['GQL', 'graphql'],
  ['{}', 'json jsonc json5 jsonl xcstrings'],
  ['#', 'css scss sass less'],
  ['<>', 'html htm xml svg plist storyboard'],
  ['MD', 'mdx markdown'],
  ['YML', 'yaml'],
  ['=', 'toml ini cfg conf env properties lock xcconfig'],
  ['$', 'sh bash zsh fish'],
  ['IMG', 'png jpg jpeg gif webp avif heic ico bmp'],
  ['ZIP', 'gz tgz tar'],
];

const badges = new Map(
  SHARED.flatMap(([badge, extensions]) =>
    extensions.split(' ').map((extension) => [extension, badge] as const),
  ),
);

/** At most three characters and never none. The name may be a path, with a line number after it. */
export function fileBadge(name: string): string {
  const path = name.replace(/(?::\d+(?:[-:]\d+)?|#L\d+(?:-L?\d+)?)$/, '');
  const file = baseName(path.replaceAll('\\', '/')).toLowerCase();
  const extension = extensionOf(file);
  if (extension === '') return /[\p{L}\p{N}]/u.exec(file)?.[0].toUpperCase() ?? '?';
  return badges.get(extension) ?? extension.slice(0, extension.length > 3 ? 2 : 3).toUpperCase();
}

/** What follows the last dot; ".env.local" is a kind of ".env". */
function extensionOf(file: string): string {
  if (/^\.env(\.|$)/.test(file)) return 'env';
  return /\.([a-z0-9]+)$/.exec(file)?.[1] ?? '';
}
