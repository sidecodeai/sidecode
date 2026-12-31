/**
 * The data the mock gateway serves: the devices, sessions and histories of
 * `fixtures.ts`, and beside them two sessions that wait at requests which reach
 * further than their title (`requests.ts`). `server.ts` and the tests that play
 * its sessions read them from here.
 */
import * as fixtures from './fixtures';
import { longArchive } from './longArchive';
import { askingHistory, askingSessions } from './requests';

export {
  CLIENT_BUILD,
  CLIENT_VERSION,
  HOME,
  commandsFor,
  deviceAgents,
  queueFor,
  recentDirs,
  repositoryAt,
  wholeCall,
} from './fixtures';
/** A81: what an agent has on a computer and not in the list. */
export { olderSessions as pastSessionsOn } from './pastSessions';

export const GATEWAY_VERSION = '0.1.0-mock';

/** The two devices the unit tests know and, beside them, a laptop that is asleep. */
export const devices = [...fixtures.devices, fixtures.offlineDevice];

/** Theirs, the two that wait, and as many archived ones as `RC_MOCK_ARCHIVE` says. */
export const sessions = [
  ...fixtures.sessions,
  ...askingSessions,
  ...fixtures.offlineSessions,
  ...longArchive(Number(process.env.RC_MOCK_ARCHIVE ?? 0)),
];

export const historyFor: typeof fixtures.historyFor = (sessionId) =>
  askingHistory(sessionId) ?? fixtures.historyFor(sessionId);

/** The branch a new session finds in its folder. */
export const branchAt: typeof fixtures.repositoryAt = () => ({ branch: 'main', dirty: false });

/** What a session is called until it has a name. */
export const UNNAMED = 'New session';
