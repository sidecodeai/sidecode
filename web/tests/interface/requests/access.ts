/** The access Codex asks for beyond its sandbox, part by part. */
import { createElement } from 'react';
import { AccessList } from '../../../src/features/chat/cards/AccessList';
import { grantsIn } from '../../../src/features/chat/cards/accessAsked';
import { onPage } from '../drawn';
import { asDrawn } from '../sentences';
import { accessSaid } from './card';
import { all } from './drawnCard';

interface Question {
  readonly name: string;
  readonly permissions: unknown;
}

export function accessOf({ permissions }: Question): object {
  const grants = grantsIn(permissions);
  if (grants === null) return {};
  const { en, 'zh-Hans': chinese } = onPage(createElement(AccessList, { grants }), (page) =>
    all(page, 'li').map((line) => line.textContent ?? ''),
  );
  return {
    access: grants.map((grant, i) => asDrawn(accessSaid(grant), { en: en[i] ?? '', 'zh-Hans': chinese[i] ?? '' })),
  };
}

const entries = (...list: readonly object[]) => ({ fileSystem: { entries: list, read: null, write: null }, network: null });

const entry = (name: string, path: object, access = 'write'): Question => ({ name, permissions: entries({ access, path }) });

const special = (value: object) => ({ type: 'special', value });

const FOLDER = { path: '/w', type: 'path' };

const inWords: readonly Question[] = [
  {
    name: 'the network, and the folders it would read and write',
    permissions: { fileSystem: { read: ['/etc'], write: ['/Users/me/dev/shared'] }, network: { enabled: true } },
  },
  entry('a path to keep away from', { path: '/w/.git', type: 'path' }, 'deny'),
  entry('a pattern of paths', { pattern: '/w/**/*.env', type: 'glob_pattern' }, 'deny'),
  entry('a path that looks like a gap in a sentence', { path: '/w/{a}/$&', type: 'path' }),
  entry('every file there is', special({ kind: 'root' })),
  entry('the folder for what is only needed now', special({ kind: 'slash_tmp' })),
  entry('the same folder of this person', special({ kind: 'tmpdir' })),
  entry('the project', special({ kind: 'project_roots', subpath: null }), 'read'),
  entry('a folder in the project', special({ kind: 'project_roots', subpath: 'docs' }), 'read'),
  entry('a folder with a Chinese name', { pattern: '文档/**', type: 'glob_pattern' }, 'deny'),
  entry('a folder in the project with a Chinese name', special({ kind: 'project_roots', subpath: '文档' })),
  {
    name: 'a path the older list and the newer both have is said once',
    permissions: { fileSystem: { entries: [{ access: 'write', path: FOLDER }, { access: 'read', path: FOLDER }], read: null, write: ['/w'] } },
  },
];

/** With one part nobody here has words for, all of it is laid out as it came. */
const asTheyCame: readonly Question[] = [
  { name: 'nothing at all', permissions: {} },
  { name: 'no object', permissions: 'everything' },
  { name: 'a network that is off', permissions: { network: { enabled: false } } },
  { name: 'a network that does not say', permissions: { network: { enabled: null } } },
  { name: 'another kind of access', permissions: { macos: { automation: true }, network: { enabled: true } } },
  { name: 'more about the network', permissions: { network: { enabled: true, hosts: ['example.com'] } } },
  { name: 'more about the files', permissions: { fileSystem: { globScanMaxDepth: 3, read: ['/etc'], write: null } } },
  entry('a place nobody here knows', special({ kind: 'minimal' })),
  { name: 'a path that is none', permissions: { fileSystem: { read: [7], write: null } } },
  entry('a way of access nobody here knows', FOLDER, 'execute'),
  { name: 'more about an entry', permissions: entries({ access: 'write', path: FOLDER, until: 'tomorrow' }) },
];

export const permissions: readonly Question[] = [...inWords, ...asTheyCame];
