/**
 * A73 (PROTOCOL §4.4, §6.1) — the line under a session's title. The gateway
 * sends it with every summary and, when nothing else of the summary changed, in
 * a `session.activity` frame of its own, every two seconds while a turn runs.
 * That frame touches one session and nothing else of it, so the list neither
 * reorders nor draws its other rows again.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useConnection } from '../src/stores/connection';
import { keyOf, useSessions } from '../src/stores/sessions';
import type { PushFrame } from '../src/protocol/frames';
import type { Session, SessionActivity } from '../src/protocol/types';
import { sessions as fixtureSessions } from '../mock/fixtures';
import type * as WsModule from '../src/lib/ws';

const { captured } = vi.hoisted(() => ({
  captured: { onFrame: null as ((frame: PushFrame) => void) | null },
}));

// The connection store owns the socket, so frames are fed through the one it opens.
vi.mock('../src/lib/ws', async (importOriginal) => ({
  ...(await importOriginal<typeof WsModule>()),
  socketUrl: () => 'ws://test/ws/app',
  AppSocket: class {
    constructor(options: { onFrame: (frame: PushFrame) => void }) {
      captured.onFrame = options.onFrame;
    }
    start(): void {
      /* nothing to dial in a test */
    }
    stop(): void {
      /* nothing to close */
    }
  },
}));

const receive = (frame: PushFrame): void => {
  if (!captured.onFrame) throw new Error('the connection store opened no socket');
  captured.onFrame(frame);
};

const thinking: SessionActivity = { kind: 'think', at: 1_798_000_000_000 };
const testing: SessionActivity = {
  kind: 'step',
  tool_kind: 'shell',
  text: 'pytest tests/test_login.py',
  at: 1_798_000_004_000,
};

const working: Session = {
  ...fixtureSessions[0]!,
  session_id: 'ses-working',
  state: 'running',
  updated_at: 7,
  activity: thinking,
};
const resting: Session = { ...fixtureSessions[0]!, session_id: 'ses-resting', updated_at: 9 };

const held = (session: Session): Session | undefined => useSessions.getState().sessions[keyOf(session)];

const activityFrame = (session: Session, activity: SessionActivity | null): PushFrame => ({
  type: 'session.activity',
  device_id: session.device_id,
  session_id: session.session_id,
  activity,
});

beforeEach(() => {
  useConnection.setState({ status: 'idle' });
  useConnection.getState().connect(() => undefined);
  useSessions.getState().replaceAll([working, resting]);
});

afterEach(() => {
  useConnection.getState().disconnect();
  useSessions.getState().reset();
});

describe('session.activity', () => {
  it('changes the line of that one session and nothing else', () => {
    receive(activityFrame(working, testing));

    expect(held(working)).toEqual({ ...working, activity: testing });
    // The very same object, so a row drawn from it has no reason to draw again.
    expect(held(resting)).toBe(resting);
  });

  it('clears the line when the gateway has nothing to say', () => {
    receive(activityFrame(working, null));

    expect(held(working)?.activity).toBeNull();
  });

  it('is skipped for a session this tab does not hold', () => {
    const before = useSessions.getState().sessions;
    receive({ ...activityFrame(working, testing), device_id: 'dev-elsewhere' } as PushFrame);
    receive(activityFrame({ ...working, session_id: 'ses-unknown' }, testing));

    expect(useSessions.getState().sessions).toBe(before);
  });

  it('gives way to the line the next summary carries', () => {
    receive(activityFrame(working, testing));
    const ended: Session = {
      ...working,
      state: 'idle',
      turn: null,
      updated_at: 11,
      activity: { kind: 'reply', text: 'Fixed the flaky login test.', at: 1_798_000_009_000 },
    };
    receive({ type: 'session.updated', session: ended });

    expect(held(working)).toBe(ended);
  });
});
