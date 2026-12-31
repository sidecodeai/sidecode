/**
 * An Archive as long as a computer's grows in a year of work, to open, scroll and search one with that many rows:
 * `RC_MOCK_ARCHIVE=500 npm run dev:mock` puts that many conversations into the Mac's beside its own. Each title begins
 * with the row's number, 1 being the most recent, so a row that is missing or stands there twice can be seen.
 */
import type { AgentId, Session } from '../src/protocol/types';
import { minutes, session } from './fixtures';

const AGENTS: readonly AgentId[] = ['claude', 'codex', 'claude', 'grok', 'pi'];

/** What was asked for, and the folder it was asked in. One is too long for its line. */
const WORK: readonly (readonly [title: string, folder: string])[] = [
  ['Fix the auth test on Windows', 'gateway'],
  ['Draw the pairing code larger on phones', 'web'],
  ['Read the token from the keychain', 'client'],
  ['Make the build reproducible', 'infra'],
  ['Port the waveform to Compose', 'android'],
  ['Compare the two queue implementations and say which one keeps the order after a restart', 'scratch'],
  ['Draft the privacy page', 'website'],
];

/** Six hours apart, each older than anything the fixtures have in that Archive by themselves. */
export const longArchive = (count: number): Session[] =>
  Array.from({ length: count }, (_, at) => {
    const number = at + 1;
    const hours = 48 + number * 6;
    const [title, folder] = WORK[number % WORK.length]!;
    return session({
      session_id: `ses-archived-${number}`,
      device_id: 'dev-mac',
      agent: AGENTS[number % AGENTS.length]!,
      title: `${number} · ${title}`,
      cwd: `/Users/me/dev/remote-control/${folder}`,
      state: 'stopped',
      control: 'none',
      archived: true,
      created_at: minutes(hours * 60 + 40),
      updated_at: minutes(hours * 60),
    });
  });
