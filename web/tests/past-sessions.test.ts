/** A81 — what `/resume` asks for, when, and which answers count (PROTOCOL.md §8, rule 31). */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { StoreApi } from 'zustand';
import { sessions } from '../mock/fixtures';
import { PAUSE_MS, pastQuery, pastSessionsFor, type PastSessions } from '../src/features/chat/pastSessions';
import type { PastSessionsResult } from '../src/protocol/frames';
import type { PastSession, Session } from '../src/protocol/types';
import { useSessions } from '../src/stores/sessions';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({ rpc: rpcMock, getSocket: () => null, setSocket: () => undefined }));

const OWN = { device_id: 'dev-mac', agent: 'claude', session_id: 'own' };

const past = (session_id: string, over: Partial<PastSession> = {}): PastSession => ({
  session_id,
  agent: 'claude',
  cwd: '/Users/me/dev/gateway',
  title: session_id,
  updated_at: 1,
  listed: false,
  ...over,
});
/** As many as are named "p1" and on. */
const many = (from: number, to: number): PastSession[] =>
  Array.from({ length: to - from + 1 }, (_, at) => past(`p${from + at}`));

let list: StoreApi<PastSessions>;
/** The answers that are still out, the first asked first. */
let out: { answer: (page: PastSessionsResult) => Promise<void>; refuse: () => Promise<void> }[];

const now = () => list.getState();
const ids = () => now().rows.map(({ session_id }) => session_id);
const asked = () => rpcMock.mock.calls.map(([type, params]) => [type, params] as const);
const lastAsked = () => asked().at(-1);

beforeEach(() => {
  vi.useFakeTimers();
  out = [];
  const settle = () => vi.advanceTimersByTimeAsync(0);
  rpcMock.mockReset();
  rpcMock.mockImplementation(
    () =>
      new Promise((resolve, reject) => {
        out.push({
          answer: async (page) => {
            resolve(page);
            await settle();
          },
          refuse: async () => {
            reject(new Error('gone'));
            await settle();
          },
        });
      }),
  );
  list = pastSessionsFor(OWN);
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the words a draft looks for', () => {
  it.each([
    ['/resume', null],
    ['/resume ', ''],
    ['/resume auth test', 'auth test'],
    ['/resume   auth \n test  ', 'auth test'],
    ['/Resume auth', 'auth'],
    ['/resumes auth', null],
    ['please /resume auth', null],
    ['', null],
  ])('%j looks for %j', (draft, words) => {
    expect(pastQuery(draft)).toBe(words);
  });

  it('are at most 200 characters, a pair of surrogates being one', () => {
    expect([...(pastQuery(`/resume ${'🐇'.repeat(300)}`) ?? '')]).toHaveLength(200);
  });
});

describe('asking', () => {
  it('does so at once for all of them', () => {
    now().search('');
    expect(now()).toMatchObject({ query: '', state: 'loading', rows: [] });
    expect(asked()).toEqual([['device.sessions', { device_id: 'dev-mac', agent: 'claude' }]]);
  });

  it('waits for a pause in the typing, and asks for the last words alone', async () => {
    for (const words of ['a', 'au', 'auth']) {
      now().search(words);
      await vi.advanceTimersByTimeAsync(PAUSE_MS - 1);
    }
    expect(asked()).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    expect(asked()).toEqual([['device.sessions', { device_id: 'dev-mac', agent: 'claude', query: 'auth' }]]);
  });

  it('asks nothing again for the same words', async () => {
    now().search('auth');
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
    now().search('auth');
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
    expect(asked()).toHaveLength(1);
  });

  it('drops an answer to words that are no longer there, and one that comes after it was shut', async () => {
    now().search('');
    now().search('auth');
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
    await out[1]!.answer({ sessions: [past('new')] });
    await out[0]!.answer({ sessions: [past('old')], next: 'c' });
    expect(now()).toMatchObject({ state: 'ready', hasMore: false });
    expect(ids()).toEqual(['new']);

    now().search('');
    now().shut();
    await out[2]!.answer({ sessions: many(1, 9) });
    expect(now()).toMatchObject({ query: null, rows: [] });
  });

  it('asks for nothing once it was shut during the pause', async () => {
    now().search('auth');
    now().shut();
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
    expect(asked()).toEqual([]);
  });

  it('takes no failure for its own either that is about other words', async () => {
    now().search('');
    now().search('auth');
    await out[0]!.refuse();
    expect(now().state).toBe('loading');
  });
});

describe('the pages', () => {
  it('leave the conversation itself out, and say when there is nothing', async () => {
    now().search('');
    await out[0]!.answer({ sessions: [past('own')] });
    expect(now()).toMatchObject({ state: 'ready', rows: [], hasMore: false });
  });

  it('are read one by one as the end comes in sight, each session once', async () => {
    now().search('');
    await out[0]!.answer({ sessions: many(1, 8), next: 'after-8' });
    expect(now()).toMatchObject({ state: 'ready', hasMore: true });
    expect(asked()).toHaveLength(1);

    now().loadMore();
    now().loadMore();
    expect(now().state).toBe('loading');
    expect(asked()).toHaveLength(2);
    expect(lastAsked()).toEqual(['device.sessions', { device_id: 'dev-mac', agent: 'claude', cursor: 'after-8' }]);

    // One of them moved between the pages.
    await out[1]!.answer({ sessions: many(8, 10) });
    expect(ids()).toEqual(many(1, 10).map(({ session_id }) => session_id));
    expect(now()).toMatchObject({ state: 'ready', hasMore: false });
    now().loadMore();
    expect(asked()).toHaveLength(2);
  });

  it('are asked for further where they are too short to bring the end out of sight', async () => {
    now().search('');
    await out[0]!.answer({ sessions: [], next: 'a' });
    expect(now()).toMatchObject({ state: 'loading', rows: [] });
    await out[1]!.answer({ sessions: many(1, 6), next: 'b' });
    expect(now().state).toBe('loading');
    expect(ids()).toHaveLength(6);
    await out[2]!.answer({ sessions: many(7, 7), next: 'c' });
    expect(now()).toMatchObject({ state: 'ready', hasMore: true });

    now().loadMore();
    await out[3]!.answer({ sessions: [], next: 'd' });
    expect(now().state).toBe('loading');
    expect(lastAsked()?.[1]).toMatchObject({ cursor: 'd' });
  });

  it('that failed are asked for again where it broke off', async () => {
    now().search('');
    await out[0]!.refuse();
    expect(now()).toMatchObject({ state: 'failed', rows: [] });
    now().loadMore();
    expect(asked()).toHaveLength(1);
    now().retry();
    await out[1]!.answer({ sessions: many(1, 7), next: 'after-7' });

    now().loadMore();
    await out[2]!.refuse();
    expect(now().state).toBe('failed');
    expect(ids()).toHaveLength(7);
    now().retry();
    expect(lastAsked()?.[1]).toMatchObject({ cursor: 'after-7' });
    await out[3]!.answer({ sessions: many(8, 8) });
    expect(ids()).toHaveLength(8);
  });

  it('begin anew when it is opened again', async () => {
    now().search('');
    await out[0]!.answer({ sessions: many(1, 7), next: 'after-7' });
    now().shut();
    now().search('');
    expect(now().rows).toEqual([]);
    expect(lastAsked()?.[1]).not.toHaveProperty('cursor');
  });
});

describe('opening one', () => {
  const session: Session = { ...sessions[0]!, session_id: 'p1' };
  const open = (row: PastSession) => {
    const went = vi.fn();
    const failed = vi.fn();
    void now().open(row).then(went, failed);
    return { went, failed };
  };

  beforeEach(() => {
    useSessions.setState({ sessions: {} });
    now().search('');
  });

  it('asks nothing for one that is in the list', async () => {
    const { went } = open(past('p1', { listed: true }));
    await vi.advanceTimersByTimeAsync(0);
    expect(went).toHaveBeenCalledExactlyOnceWith('p1');
    expect(asked()).toHaveLength(1);
  });

  it.each([
    ['is not in it', {}],
    ['is archived there', { listed: true, archived: true }],
  ])('has the device bring one that %s, and takes no other meanwhile', async (_, over) => {
    const { went } = open(past('p1', over));
    expect(now().opening).toBe('p1');
    expect(lastAsked()).toEqual(['session.open', { device_id: 'dev-mac', agent: 'claude', session_id: 'p1' }]);
    const other = open(past('p2', { listed: true }));
    await vi.advanceTimersByTimeAsync(0);
    expect(other.went).toHaveBeenCalledExactlyOnceWith(null);

    await out[1]!.answer({ session } as never);
    expect(went).toHaveBeenCalledExactlyOnceWith('p1');
    expect(now().opening).toBeNull();
    expect(Object.values(useSessions.getState().sessions)).toEqual([session]);
  });

  it('can be tried again after a refusal', async () => {
    const { went, failed } = open(past('p1'));
    await out[1]!.refuse();
    expect(failed).toHaveBeenCalledOnce();
    expect(went).not.toHaveBeenCalled();
    expect(now().opening).toBeNull();
  });

  it.each([
    ['the words have changed', () => now().search('auth')],
    ['it was put away', () => now().shut()],
  ])('goes nowhere once %s, and is in the list all the same', async (_, change) => {
    const { went } = open(past('p1'));
    change();
    await out[1]!.answer({ session } as never);
    expect(went).toHaveBeenCalledExactlyOnceWith(null);
    expect(Object.values(useSessions.getState().sessions)).toEqual([session]);

    const late = open(past('p2'));
    now().search('other');
    await out[2]!.refuse();
    expect(late.failed).not.toHaveBeenCalled();
  });
});
