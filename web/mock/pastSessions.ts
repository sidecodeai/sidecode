/**
 * A81 — what the mock's agents have on the Mac beside the sessions in the list, and how a device answers for
 * both: `device.sessions` a page at a time, and `session.open` with a session that has a short history.
 */
import type { AgentId, PastSession, Session, SessionEvent } from '../src/protocol/types';

/** How long the device looks for them, and how long it takes to open one. */
export const PAST_MS = 300;

const PAGE = 30;
const DAY = 24 * 60 * 60_000;
const DEV = '/Users/me/dev';

/** The title, the folder below `~/dev`, and how many days ago it was used last. */
type Older = readonly [title: string, folder: string, days: number];

const CLAUDE: readonly Older[] = [
  ['Fix the auth test on Windows', 'gateway', 4],
  ['Trim the session index to thirty days', 'gateway', 5],
  ['Draw the pairing code larger on phones', 'web', 6],
  ['', 'scratch', 6],
  ['Move the release notes into the feed', 'website', 8],
  ['Why does the relay drop the last chunk?', 'gateway', 9],
  ['Add a health check to the compose file', 'infra', 11],
  ['Sort the devices by when they were last seen', 'web', 12],
  ['Read the token from the keychain', 'client', 13],
  ['Replace the hand-written date parser', 'client', 15],
  ['Lay the settings out in two columns', 'web', 16],
  ['Find the slow query on the usage page', 'gateway', 18],
  ['Write the migration for account emails', 'gateway', 19],
  ['Try the new markdown parser', 'scratch', 21],
  ['Make the build reproducible', 'infra', 23],
  ['Explain the retry rules to a newcomer', 'docs', 24],
  ['Cut the start-up time of the client', 'client', 27],
  ['Collect the licences of the dependencies', 'infra', 29],
  ['Rename the notification channels', 'android', 31],
  ['Port the waveform to Compose', 'android', 33],
  ['Check the contrast of the secondary text', 'web', 36],
  ['Keep the scroll position over a reload', 'web', 38],
  ['Test the backup by restoring it', 'infra', 41],
  ['Send the crash log with the report', 'client', 44],
  ['Fold long outputs in the transcript', 'web', 47],
  ['Draft the privacy page', 'website', 50],
  ['Compare the two queue implementations', 'scratch', 53],
  ['Drop the unused feature flags', 'gateway', 57],
  ['Let the installer pick the architecture', 'infra', 61],
  ['Translate the onboarding', 'website', 66],
  ['Measure the socket reconnects', 'gateway', 71],
  ['Set up the linter', 'web', 77],
  ['First sketch of the timeline', 'web', 84],
  ['Hello', 'scratch', 90],
];

const CODEX: readonly Older[] = [
  ['Review the auth test on Windows', 'gateway', 4],
  ['Split the exporter into two crates', 'gateway', 14],
  ['Generate the client from the schema', 'client', 26],
  ['Bench the diff view', 'web', 45],
];

const older = (agent: AgentId, sessions: readonly Older[]): PastSession[] =>
  sessions.map(([title, folder, days], at) => ({
    session_id: `past-${agent}-${at + 1}`,
    agent,
    cwd: `${DEV}/${folder}`,
    title,
    updated_at: Date.now() - days * DAY,
    created_at: Date.now() - days * DAY - 40 * 60_000,
    ...(folder === 'scratch' ? {} : { branch: 'main' }),
    listed: false,
  }));

const MAC = [...older('claude', CLAUDE), ...older('codex', CODEX)];

/** What the fixtures' agents have on a computer and not in the list. */
export const olderSessions = (deviceId: string, agent: AgentId): PastSession[] =>
  deviceId === 'dev-mac' ? MAC.filter((session) => session.agent === agent) : [];

const inList = (session: Session): PastSession => ({
  session_id: session.session_id,
  agent: session.agent,
  cwd: session.cwd,
  title: session.title,
  updated_at: session.updated_at,
  created_at: session.created_at,
  ...(session.git ? { branch: session.git.branch } : {}),
  listed: true,
  ...(session.archived ? { archived: true } : {}),
});

/** All of an agent's on a computer, the most recently used first. */
export function pastSessions(listed: readonly Session[], notListed: readonly PastSession[]): PastSession[] {
  const known = new Set(listed.map(({ session_id }) => session_id));
  return [...listed.map(inList), ...notListed.filter(({ session_id }) => !known.has(session_id))].sort(
    (one, other) => other.updated_at - one.updated_at,
  );
}

export interface PastQuestion {
  query?: unknown;
  cwd?: unknown;
  cursor?: unknown;
  limit?: unknown;
}

/** One page, or null for a cursor that is none of the device's. */
export function pastPage(
  sessions: readonly PastSession[],
  { query, cwd, cursor, limit }: PastQuestion,
): { sessions: PastSession[]; next?: string } | null {
  const from = cursor === undefined ? 0 : Number(/^after-(\d+)$/.exec(String(cursor))?.[1] ?? Number.NaN);
  if (Number.isNaN(from)) return null;
  const words = typeof query === 'string' ? query.toLowerCase().split(/\s+/).filter(Boolean) : [];
  const found = sessions.filter(
    (session) =>
      (typeof cwd !== 'string' || session.cwd === cwd) &&
      words.every((word) => `${session.title}\n${session.cwd}`.toLowerCase().includes(word)),
  );
  const to = from + (typeof limit === 'number' ? limit : PAGE);
  return { sessions: found.slice(from, to), ...(to < found.length ? { next: `after-${to}` } : {}) };
}

/** The session it is in the list. Nobody holds it until somebody writes. */
export const openedSession = (
  deviceId: string,
  { session_id, agent, title, cwd, branch, updated_at, created_at }: PastSession,
  settings: Pick<Session, 'model' | 'permission_mode' | 'effort'>,
): Session => ({
  session_id,
  device_id: deviceId,
  agent,
  title,
  cwd,
  git: branch === undefined ? null : { branch, dirty: false, ahead: 0, behind: 0, worktree: false },
  state: 'idle',
  state_detail: null,
  origin: 'terminal',
  control: 'none',
  ...settings,
  created_at: created_at ?? updated_at,
  updated_at,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
});

/** What was said in it, as far as the device reads it back. */
export function pastHistory({ session_id: id, title, cwd, updated_at }: PastSession): SessionEvent[] {
  const began = updated_at - 6 * 60_000;
  return [
    {
      seq: 1,
      ts: began,
      kind: 'user_message',
      block_id: `${id}-u1`,
      source: 'terminal',
      text: title || 'what is in this folder?',
    },
    {
      seq: 2,
      ts: began + 4_000,
      kind: 'assistant_text',
      block_id: `${id}-a1`,
      done: true,
      text: `Looking around in \`${cwd.split('/').at(-1)}\` first.`,
    },
    {
      seq: 3,
      ts: began + 90_000,
      kind: 'user_message',
      block_id: `${id}-u2`,
      source: 'terminal',
      text: 'go on, and keep it small',
    },
    {
      seq: 4,
      ts: updated_at,
      kind: 'assistant_text',
      block_id: `${id}-a2`,
      done: true,
      text: 'Done. It is one small change, and the tests are green.',
    },
  ];
}
