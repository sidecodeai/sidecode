/**
 * What became of a `session.create` that was never answered. The device does
 * not recognise the same request twice, so asking again could start a second
 * session; the list says whether the first one did.
 *
 * It is a guess, by what the request asked for, so the caller sends nothing to
 * what it finds.
 */
import { api } from '../../../lib/api';
import { tildePath } from '../../../lib/format';
import type { CreateSessionParams } from '../../../protocol/frames';
import type { Session } from '../../../protocol/types';
import { keyOf, useSessions, type SessionKey } from '../../../stores/sessions';

/** Where the device keeps the worktrees it adds to a repository. */
const WORKTREES = '/.rc-worktrees/';

/** The list is asked for this many times at most, this far apart. */
const LOOKS = 8;
const LOOK_EVERY_MS = 2_000;

/** The sessions this tab knew of when the request left; null when it knew of none for sure. */
export type KnownSessions = ReadonlySet<SessionKey> | null;

export function knownSessions(): KnownSessions {
  const { loaded, sessions } = useSessions.getState();
  return loaded ? new Set(Object.keys(sessions)) : null;
}

/** One spelling of a folder: the device answers with the full path of what may have been typed as `~/dev/`. */
const plain = (path: string): string => tildePath(path.trim()).replace(/(.)\/+$/, '$1');

/**
 * Whether a session runs where the request asked. In a worktree it runs in a
 * folder the device made under the root of the repository, which the folder
 * asked for is, or is inside.
 */
function runsIn(session: Session, params: CreateSessionParams): boolean {
  const asked = plain(params.cwd);
  const cwd = plain(session.cwd);
  if (params.worktree !== true) return cwd === asked;
  const cut = cwd.lastIndexOf(WORKTREES);
  if (cut === -1) return false;
  const root = cwd.slice(0, cut);
  return asked === root || asked.startsWith(`${root}/`);
}

/** The sessions that may be the one asked for: new since then, and started from an app as it was. */
export function startedSince(
  list: readonly Session[],
  known: ReadonlySet<SessionKey>,
  params: CreateSessionParams,
): Session[] {
  return list.filter(
    (session) =>
      session.device_id === params.device_id &&
      session.agent === params.agent &&
      session.origin === 'remote' &&
      !known.has(keyOf(session)) &&
      runsIn(session, params),
  );
}

const pause = (ms: number): Promise<void> =>
  new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });

/**
 * The one session the request can have started, or null when there is none, or
 * more than one, or no way to tell. The list is asked for again while the
 * gateway cannot be reached, and while the session is still starting: some
 * agents name it anew once they run. `wanted` turning false ends the search,
 * with nothing more written.
 */
export async function findStarted(
  params: CreateSessionParams,
  known: KnownSessions,
  wanted: () => boolean,
): Promise<Session | null> {
  if (known === null) return null;
  for (let look = 0; look < LOOKS; look += 1) {
    if (look > 0) await pause(LOOK_EVERY_MS);
    if (!wanted()) return null;
    const list = await readList();
    if (!wanted()) return null;
    if (list === null) continue;
    useSessions.getState().replaceAll(list);
    const [found, ...others] = startedSince(list, known, params);
    if (found === undefined || others.length > 0) return null;
    if (found.state !== 'starting') return found;
  }
  return null;
}

async function readList(): Promise<Session[] | null> {
  try {
    return (await api.sessions()).sessions;
  } catch {
    return null;
  }
}
