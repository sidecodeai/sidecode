/** What `RC_MOCK_ARCHIVE` puts into the Archive of the mock's Mac. */
import { expect, it } from 'vitest';
import { sessions } from '../mock/fixtures';
import { longArchive } from '../mock/longArchive';

it('gives every row a number of its own, the most recent the first, older than what is archived there', () => {
  const archived = longArchive(500);
  expect(archived.map(({ title }) => parseInt(title, 10))).toEqual(Array.from({ length: 500 }, (_, at) => at + 1));
  expect(new Set(archived.map(({ session_id }) => session_id)).size).toBe(500);
  expect(archived.every((session) => session.archived && session.device_id === 'dev-mac')).toBe(true);
  const times = archived.map(({ updated_at }) => updated_at);
  expect(times).toEqual([...times].sort((a, b) => b - a));
  const own = sessions.filter((session) => session.archived).map(({ updated_at }) => updated_at);
  expect(times[0]).toBeLessThan(Math.min(...own));
});
