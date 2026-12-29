/**
 * The access Codex asks for beyond what its sandbox lets it do, part by part, so
 * that a card can say it in words: the network, and the files it would read or
 * write. With one part that has no words here there are none at all: what is
 * said would pass for all that is asked.
 */
import { tildePath } from '../../../lib/format';
import { strings } from '../../../strings';
import { isObject, type ToolInput } from './toolInput';

export type Grant = { access: 'network' } | { access: FileAccess; place: Place };

type FileAccess = 'read' | 'write' | 'deny';

/** A path or a pattern of them, every file there is, or the project and perhaps a path in it. */
type Place = { path: string } | { all: true } | { project: string | null };

/** What the request asks for, each part once; null where it holds anything nobody here knows. */
export function grantsIn(permissions: unknown): Grant[] | null {
  const asked = partsIn(permissions);
  const network = partsIn(asked.network);
  const files = partsIn(asked.fileSystem);
  const isKnown =
    hasOnly(asked, 'network', 'fileSystem') &&
    hasOnly(network, 'enabled') &&
    hasOnly(files, 'read', 'write', 'entries');
  const grants = [
    ...networkGrants(network.enabled),
    ...itemsIn(files.read).map((path) => fileGrant('read', { type: 'path', path })),
    ...itemsIn(files.write).map((path) => fileGrant('write', { type: 'path', path })),
    ...itemsIn(files.entries).map(entryGrant),
  ];
  const known = grants.filter((grant) => grant !== null);
  return isKnown && known.length > 0 && known.length === grants.length ? eachOnce(known) : null;
}

/** The parts of what is there. Anything but an object is one part, which nobody here knows. */
function partsIn(value: unknown): ToolInput {
  if (value === undefined || value === null) return {};
  return isObject(value) ? value : { unknown: value };
}

/** Whether there is nothing in it but the parts named. */
const hasOnly = (parts: ToolInput, ...names: string[]): boolean =>
  Object.entries(parts).every(([name, value]) => value === null || names.includes(name));

function itemsIn(value: unknown): unknown[] {
  if (value === undefined || value === null) return [];
  return Array.isArray(value) ? value : [value];
}

/** The older lists of paths say again what the entries do. */
function eachOnce(grants: Grant[]): Grant[] {
  const written = grants.map((grant) => JSON.stringify(grant));
  return grants.filter((_, index) => written.indexOf(written[index]!) === index);
}

function networkGrants(enabled: unknown): (Grant | null)[] {
  if (enabled === undefined || enabled === false) return [];
  return [enabled === true ? { access: 'network' } : null];
}

function entryGrant(entry: unknown): Grant | null {
  const parts = partsIn(entry);
  const { access } = parts;
  if (!hasOnly(parts, 'path', 'access')) return null;
  return access === 'read' || access === 'write' || access === 'deny' ? fileGrant(access, parts.path) : null;
}

function fileGrant(access: FileAccess, path: unknown): Grant | null {
  const place = placeIn(partsIn(path));
  return place && { access, place };
}

function placeIn(path: ToolInput): Place | null {
  switch (path.type) {
    case 'path':
      return hasOnly(path, 'type', 'path') ? writtenPlace(path.path) : null;
    case 'glob_pattern':
      return hasOnly(path, 'type', 'pattern') ? writtenPlace(path.pattern) : null;
    case 'special':
      return hasOnly(path, 'type', 'value') ? specialPlace(partsIn(path.value)) : null;
    default:
      return null;
  }
}

const writtenPlace = (path: unknown): Place | null => (typeof path === 'string' ? { path } : null);

function specialPlace(place: ToolInput): Place | null {
  const { kind, subpath = null } = place;
  if (!hasOnly(place, 'kind', 'subpath')) return null;
  if (kind === 'root') return { all: true };
  if (kind === 'slash_tmp') return { path: '/tmp' };
  if (kind === 'tmpdir') return { path: '$TMPDIR' };
  const isPath = subpath === null || typeof subpath === 'string';
  return kind === 'project_roots' && isPath ? { project: subpath } : null;
}

/** "write to ~/dev/shared": a line of the card by itself, and what "You allowed" goes on with. */
export const grantWords = (grant: Grant): string => grantPhrase(grant).replace('{a}', () => grantPath(grant));

/** The same with a gap for the path (`phrase`), which the card draws name by name. */
export function grantPhrase(grant: Grant): string {
  const words = strings.approvals.access;
  return grant.access === 'network' ? words.network : words[grant.access](placePhrase(grant.place));
}

function placePhrase(place: Place): string {
  if ('path' in place) return '{a}';
  const { everyFile, project, inProject } = strings.approvals.access;
  if ('all' in place) return everyFile;
  return place.project === null ? project : inProject('{a}');
}

/** The path a grant names, or '' where it names none. */
export function grantPath(grant: Grant): string {
  if (grant.access === 'network' || 'all' in grant.place) return '';
  return 'path' in grant.place ? tildePath(grant.place.path) : (grant.place.project ?? '');
}
