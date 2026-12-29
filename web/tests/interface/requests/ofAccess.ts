/** Access beyond its sandbox, which Codex asks for by itself. The list `access` has every kind of it. */
import { asks, type Fields, type Question } from './approval';

const NETWORK = { enabled: true };

const more = (name: string, input: Record<string, unknown>, fields: Fields = {}): Question =>
  asks(name, { tool: 'Permissions', tool_kind: 'other', title: 'additional permissions', input, ...fields }, { who: 'Codex' });

export const ofAccess: readonly Question[] = [
  more('the access asked for, with the reason as the title', {
    permissions: { fileSystem: { read: null, write: ['/Users/me/Library/Caches'] }, network: NETWORK },
    reason: 'Install the browser the tests need',
  }),
  more(
    'access for no reason, and the folder it is asked in',
    { cwd: '/w', permissions: { fileSystem: null, network: NETWORK }, reason: '' },
    { tool: 'permissions' },
  ),
  more('access with a part there are no words for is laid out as it came', {
    permissions: { fileSystem: null, macos: { automation: true }, network: NETWORK },
  }),
  more(
    "a server's tool of that name asks for no access",
    { permissions: { fileSystem: null, network: NETWORK } },
    { tool: 'permissions', tool_kind: 'mcp', title: 'permissions' },
  ),
];
