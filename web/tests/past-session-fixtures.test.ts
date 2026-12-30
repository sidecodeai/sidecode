/**
 * A81 — the examples of past sessions from `protocol/fixtures/`, decoded the way the app reads them, and the
 * mock gateway's answers, which are held to the same shape.
 */
import { describe, expect, it } from 'vitest';
import { claudeAgent, codexAgent, sessions } from '../mock/fixtures';
import { olderSessions, openedSession, pastHistory, pastPage, pastSessions } from '../mock/pastSessions';
import type { PastSessionsResult, Reply, RequestParams, SessionResult } from '../src/protocol/frames';
import type { PastSession } from '../src/protocol/types';
import { fixturesAvailable, readFixture } from './fixtures';
import { isEvent } from './protocolSchema';

const FIELDS = ['session_id', 'agent', 'cwd', 'title', 'updated_at', 'created_at', 'branch', 'listed', 'archived'];

function resultOf<T>(name: string): T {
  const reply = readFixture<Reply<T>>(name);
  if (!reply.ok) throw new Error(`${name} is not an ok reply`);
  return reply.result;
}

const expectPast = (session: PastSession): void => {
  expect(FIELDS).toEqual(expect.arrayContaining(Object.keys(session)));
  for (const text of [session.session_id, session.agent, session.cwd, session.title]) expect(typeof text).toBe('string');
  expect(typeof session.updated_at).toBe('number');
  expect(typeof session.listed).toBe('boolean');
};

describe.runIf(fixturesAvailable())('the examples', () => {
  it('ask for a page, and with its cursor for the next one', () => {
    type Asked = RequestParams<'device.sessions'> & { type: string; id: string };
    const { id: first, ...ask } = readFixture<Asked>('app/device.sessions.json');
    const { id: second, cursor, ...next } = readFixture<Asked>('app/device.sessions.next.json');
    expect(second).not.toBe(first);
    expect(next).toEqual(ask);
    expect(cursor).toBe(resultOf<PastSessionsResult>('app/reply.device.sessions.json').next);
  });

  it('answer with sessions in the list and not, one of them without a title', () => {
    const { sessions: found } = resultOf<PastSessionsResult>('app/reply.device.sessions.json');
    found.forEach(expectPast);
    expect(found.map(({ title, listed, archived }) => [title !== '', listed, archived])).toEqual([
      [true, false, undefined],
      [false, true, true],
    ]);
  });

  it('bring one into the list, which nobody holds then', () => {
    const ask = readFixture<RequestParams<'session.open'>>('app/session.open.json');
    const { session } = resultOf<SessionResult>('app/reply.session.open.json');
    expect(session).toMatchObject({ session_id: ask.session_id, control: 'none', state: 'idle', archived: false });
  });
});

describe('the mock’s past sessions', () => {
  const on = (agent: string) =>
    pastSessions(
      sessions.filter((session) => session.device_id === 'dev-mac' && session.agent === agent),
      olderSessions('dev-mac', agent),
    );

  it('are Claude Code’s and Codex’, which both can look for them', () => {
    for (const { agent, capabilities } of [claudeAgent, codexAgent]) {
      expect(capabilities).toContain('past_sessions');
      expect(olderSessions('dev-mac', agent).length).toBeGreaterThan(0);
    }
    const older = olderSessions('dev-mac', 'claude');
    expect(older).toHaveLength(34);
    expect(older.filter(({ title }) => title === '')).toHaveLength(1);
    expect(on('claude').filter(({ archived }) => archived)).toHaveLength(1);
    on('claude').forEach(expectPast);
  });

  it('come in two pages, the newest first, and none twice', () => {
    const all = on('claude');
    const first = pastPage(all, {});
    expect(first?.sessions).toHaveLength(30);
    const second = pastPage(all, { cursor: first?.next });
    expect(second).not.toHaveProperty('next');
    const read = [...(first?.sessions ?? []), ...(second?.sessions ?? [])];
    expect(read).toEqual(all);
    const times = read.map(({ updated_at }) => updated_at);
    expect(times).toEqual([...times].sort((one, other) => other - one));
    expect(pastPage(all, { cursor: 'of another' })).toBeNull();
  });

  it('are found by every word, in the title or the folder, whatever the case', () => {
    const found = pastPage(on('claude'), { query: 'AUTH gateway' })?.sessions ?? [];
    expect(found.map(({ title }) => title)).toContain('Fix the auth test on Windows');
    expect(pastPage(on('claude'), { query: 'auth nowhere' })?.sessions).toEqual([]);
  });

  it('open with what was said in them, and keep their time', () => {
    for (const past of olderSessions('dev-mac', 'claude')) {
      const session = openedSession('dev-mac', past, { model: null, permission_mode: null, effort: null });
      expect(session).toMatchObject({ control: 'none', state: 'idle', updated_at: past.updated_at });
      const history = pastHistory(past);
      expect(history.length).toBeGreaterThan(0);
      expect(history.filter((event) => !isEvent(event))).toEqual([]);
      expect(history.at(-1)?.ts).toBe(past.updated_at);
    }
  });
});
