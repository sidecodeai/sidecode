/**
 * When a connection that is away counts as lost (`lib/watchAway.ts`): the pages say so from then on,
 * and what shows an agent at work stands still. A connection that comes back sooner was never worth
 * a word, the tries to make one are not what is counted, and neither is time nobody spent looking.
 *
 * And what goes down with it: a request nobody answered says nothing of the conversation it was
 * for. Here because only the real socket knows in which order it tells of the two.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ServerFrame } from '../src/protocol/frames';
import { useChat } from '../src/stores/chat';
import { LOST_AFTER_MS } from '../src/lib/watchAway';
import { useConnection } from '../src/stores/connection';
import { hasGap } from '../src/stores/timeline';
import { strings } from '../src/strings';
import { numbered, said } from './timelineItems';

/** The page's WebSocket, which the test opens, answers over and drops. */
class FakeSocket {
  static latest: FakeSocket;
  sent: { type: string; id: string }[] = [];
  onopen: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: unknown) => void) | null = null;
  constructor() {
    FakeSocket.latest = this;
  }
  send(text: string): void {
    this.sent.push(JSON.parse(text) as { type: string; id: string });
  }
  close(): void {}
}

const T0 = 1_000_000;
const opens = () => FakeSocket.latest.onopen?.({});
const drops = (code = 1006) => FakeSocket.latest.onclose?.({ code });
const after = (ms: number) => vi.advanceTimersByTime(ms);
const lostSince = () => useConnection.getState().lostSince;
/** Puts the page behind another one, or in front again. */
const stands = (state: DocumentVisibilityState) =>
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state });

beforeEach(() => {
  vi.useFakeTimers({ now: T0 });
  vi.stubGlobal('WebSocket', FakeSocket);
  useConnection.getState().connect(vi.fn());
});

afterEach(() => {
  useConnection.getState().disconnect();
  Reflect.deleteProperty(document, 'visibilityState');
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('a connection that is away', () => {
  it('was never lost when it comes back sooner', () => {
    opens();
    drops();
    after(LOST_AFTER_MS - 1);
    expect(useConnection.getState().status).toBe('reconnecting');
    expect(lostSince()).toBeNull();

    opens();
    after(10 * LOST_AFTER_MS);
    expect(lostSince()).toBeNull();
  });

  it('is lost after three seconds, however many tries are made in them, and until one works', () => {
    opens();
    drops();
    for (let second = 0; second < 3; second += 1) {
      expect(lostSince()).toBeNull();
      after(1_000);
      drops();
    }
    expect(LOST_AFTER_MS).toBe(3_000);
    expect(lostSince()).toBe(T0 + 3_000);

    after(20_000);
    drops();
    expect(lostSince()).toBe(T0 + 3_000);

    after(5_000);
    opens();
    expect(lostSince()).toBeNull();
  });

  it('is lost as well when it was never there', () => {
    expect(useConnection.getState().status).toBe('connecting');
    after(LOST_AFTER_MS);
    expect(lostSince()).toBe(T0 + LOST_AFTER_MS);
  });

  // What was due while the computer slept is all due when it wakes, and the connection is back a moment later.
  it('is given its three seconds again when the page wakes up', () => {
    opens();
    drops();
    after(1_500);
    vi.setSystemTime(Date.now() + 600_000);
    after(LOST_AFTER_MS);
    expect(lostSince()).toBeNull();
    after(1_000);
    expect(lostSince()).not.toBeNull();
  });

  it('is not given up behind another page, and starts anew when the page is in front again', () => {
    opens();
    drops();
    stands('hidden');
    after(60_000);
    expect(lostSince()).toBeNull();

    stands('visible');
    after(LOST_AFTER_MS - 1);
    expect(lostSince()).toBeNull();
    after(1);
    expect(lostSince()).not.toBeNull();

    // Nobody sees it said there, and back in front it would be gone in a blink.
    stands('hidden');
    after(1_000);
    expect(lostSince()).toBeNull();
  });

  it.each([
    ['a sign-out', () => useConnection.getState().disconnect()],
    ['a login that is no longer good', () => drops(4401)],
  ])('is not waited for after %s', (_, ends) => {
    opens();
    drops();
    after(1_000);
    ends();
    after(10 * LOST_AFTER_MS);
    expect(useConnection.getState().status).toBe('closed');
    expect(lostSince()).toBeNull();
  });
});

describe('a conversation that was asked for when the connection went', () => {
  const KEY = 'dev-1/ses-1';
  const chat = () => useChat.getState().sessions[KEY];
  const open = () => useChat.getState().open('dev-1', 'ses-1');
  /** Lets what was promised come out. */
  const settled = () => vi.advanceTimersByTimeAsync(0);

  /** The gateway's answer to the latest request for history. */
  const answer = async (reply: { ok: true; result: unknown } | { ok: false; error: { code: string; message: string } }) => {
    const asked = FakeSocket.latest.sent.findLast(({ type }) => type === 'session.history');
    if (!asked) throw new Error('no history was asked for');
    FakeSocket.latest.onmessage?.({ data: JSON.stringify({ type: 'reply', id: asked.id, ...reply } as ServerFrame) });
    await settled();
  };

  afterEach(() => useChat.setState({ sessions: {} }));

  it('has not failed, and is read once the connection is back', async () => {
    opens();
    open();
    expect(chat()?.historyLoading).toBe(true);
    drops();
    await settled();
    expect(chat()).toMatchObject({ subscription: 'pending', historyLoading: false, historyLoaded: false, error: null });

    // Asked again before that, it is not the device that does not answer.
    useChat.getState().retry(KEY);
    await settled();
    expect(chat()?.error).toBeNull();

    after(1_000);
    opens();
    open();
    await answer({ ok: true, result: { events: numbered(said('a1')), has_more: false } });
    expect(chat()).toMatchObject({ historyLoaded: true, error: null });
    expect(chat()?.timeline.order).toEqual(['a1']);
  });

  it('keeps the failure its device had answered with', async () => {
    opens();
    open();
    await answer({ ok: false, error: { code: 'device_offline', message: '' } });
    expect(chat()?.error).toBe(strings.errors.deviceOffline);
    drops();
    await settled();
    expect(chat()?.error).toBe(strings.errors.deviceOffline);
  });

  it('still misses what a repair was asking for', async () => {
    opens();
    open();
    await answer({ ok: true, result: { events: numbered(said('a1')), has_more: false } });
    const later = { ...numbered(said('a4'))[0]!, seq: 4 };
    useChat.getState().ingestEvent('ses-1', later, 'dev-1');
    expect(chat()?.repairing).toBe(true);
    drops();
    await settled();
    expect(chat()).toMatchObject({ repairing: false, error: null });
    expect(hasGap(chat()!.timeline)).toBe(true);
  });
});
