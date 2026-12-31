/**
 * A85 — a command among the messages, as an app meets it at the mock gateway: what the server answers, and
 * what a session goes on with. It is the server itself, without a port, on a clock that the test moves.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { WebSocket } from 'ws';
import type { SendMode } from '../src/protocol/frames';
import type { SessionEvent } from '../src/protocol/types';

vi.mock('node:http', () => {
  const createServer = () => ({ on: () => undefined, listen: () => undefined });
  return { createServer, default: { createServer } };
});
vi.mock('ws', () => ({ WebSocketServer: class {} }));

/** Claude Code as the device runs it, in a terminal the device types into, and Codex. */
const DRIVEN = 'ses-push';
const TERMINAL = 'ses-shared';
const CODEX = 'ses-otlp';

/** A turn has begun by then, and is not at its card yet. */
const A_MOMENT = 1_000;
/** Longer than anything takes that waits for nobody. */
const A_WHILE = 20_000;

interface Frame {
  type: string;
  id: string;
  session_id: string;
  event: SessionEvent;
  ok: boolean;
  result: unknown;
  error: { code: string; message: string };
}

/** What an event tells of who is served when. What the agent says and does itself is left out. */
function told(event: SessionEvent): string[] {
  switch (event.kind) {
    case 'queue':
      return [`waiting: ${event.pending.map(({ text }) => text).join(', ') || 'nothing'}`];
    case 'user_message':
      return [`${event.block_id}: ${event.text}`];
    case 'turn_started':
      return ['a turn begins'];
    case 'turn_completed':
      return [`the turn ends: ${event.stop_reason}`];
    case 'notice':
      return [event.text];
    case 'approval':
      return [`the card is ${event.status}`];
    default:
      return [];
  }
}
const COMPACTED = 'Context was compacted; earlier turns are summarised.';

/** An app that watches one session of a mock that was just started. */
async function open(sessionId: string) {
  vi.useFakeTimers();
  vi.resetModules();
  const { onAppSocket } = await import('../mock/server');
  const { getAccount } = await import('../mock/accounts');

  const answers = new Map<string, unknown>();
  const events: SessionEvent[] = [];
  let card: Extract<SessionEvent, { kind: 'approval' }> | undefined;
  let hears: (raw: string) => void = () => undefined;
  const socket = {
    OPEN: 1,
    readyState: 1,
    send: (raw: string) => {
      const { type, id, session_id, event, ok, result, error } = JSON.parse(raw) as Frame;
      if (type === 'reply') answers.set(id, ok ? result : `${error.code}: ${error.message}`);
      if (type !== 'session.event' || session_id !== sessionId) return;
      events.push(event);
      if (event.kind === 'approval') card = event;
    },
    on: (name: string, listener: (raw: string) => void) => {
      if (name === 'message') hears = listener;
    },
  };
  onAppSocket(socket as unknown as WebSocket, getAccount('admin')!);

  const ask = (type: string, params: object = {}, id = type) => {
    hears(JSON.stringify({ type, id, session_id: sessionId, ...params }));
    return answers.get(id);
  };
  ask('session.subscribe');
  return {
    ask,
    /** Sends a text under an id, which its row has as well. */
    send: (id: string, text: string, mode: SendMode = 'auto') => ask('session.send', { text, mode }, id),
    /** Lets the agent do what its card asks. */
    allow: () => ask('session.approve', { request_id: card?.request_id, option_id: card?.options[0]?.id }),
    pass: (ms: number) => void vi.advanceTimersByTime(ms),
    /** What was told since this was last asked for. */
    story: () => events.splice(0).flatMap(told),
  };
}

/** The same, with a turn under way for `ms`. */
async function atWork(sessionId: string, ms = A_MOMENT) {
  const app = await open(sessionId);
  app.send('m-1', 'Tidy the flags');
  app.pass(ms);
  app.story();
  return app;
}

const queued = (id: string) => ({ accepted: 'queued', queued_id: id });

afterEach(() => {
  vi.useRealTimers();
});

describe('a command in the queue', () => {
  it('runs when its turn comes, and what stands behind it goes next', async () => {
    const app = await atWork(DRIVEN);
    expect(app.send('c-1', '/compact keep the plan', 'queue')).toEqual(queued('c-1'));
    expect(app.send('m-2', 'Then the tests', 'queue')).toEqual(queued('m-2'));
    app.ask('session.stop');
    app.pass(A_WHILE);
    expect(app.story()).toEqual([
      'waiting: /compact keep the plan',
      'waiting: /compact keep the plan, Then the tests',
      'the turn ends: interrupted',
      'waiting: Then the tests',
      'c-1: /compact keep the plan',
      COMPACTED,
      'waiting: nothing',
      'a turn begins',
      'm-2: Then the tests',
      'the card is pending',
    ]);
  });

  it('does so in a terminal as well', async () => {
    const app = await atWork(TERMINAL, A_WHILE);
    app.send('c-1', '/compact', 'queue');
    app.send('m-2', 'Then the tests', 'queue');
    app.pass(A_WHILE);
    app.allow();
    app.pass(A_WHILE);
    expect(app.story()).toEqual([
      'waiting: /compact',
      'waiting: /compact, Then the tests',
      'the card is resolved',
      'the turn ends: completed',
      'waiting: Then the tests',
      'c-1: /compact',
      COMPACTED,
      'm-2: Then the tests',
      'waiting: nothing',
      'a turn begins',
      'the turn ends: completed',
    ]);
  });
});

describe('what is sent for the queue while nothing goes on', () => {
  it.each([
    [DRIVEN, '/compact', 'queued'],
    [DRIVEN, 'Tidy the flags', 'queued'],
    [TERMINAL, '/compact', 'queued'],
    [TERMINAL, 'Tidy the flags', 'sent'],
  ])('goes to %s, %s, and is answered before that: %s', async (session, words, accepted) => {
    const app = await open(session);
    expect(app.send('id-1', words, 'queue')).toMatchObject({ accepted });
    expect(app.story()).not.toContain(`id-1: ${words}`);
    app.pass(A_WHILE);
    expect(app.story()).toContain(`id-1: ${words}`);
  });
});

describe('a command that interrupts', () => {
  it('is answered before it runs, as the next thing that does, whatever waits', async () => {
    const app = await atWork(DRIVEN);
    app.send('m-2', 'Then the tests', 'queue');
    app.story();
    expect(app.send('c-1', '/compact', 'interrupt')).toEqual(queued('c-1'));
    expect(app.story()).toEqual(['the turn ends: interrupted', 'waiting: /compact, Then the tests']);
    app.pass(A_WHILE);
    expect(app.story()).toEqual([
      'waiting: Then the tests',
      'c-1: /compact',
      COMPACTED,
      'waiting: nothing',
      'a turn begins',
      'm-2: Then the tests',
      'the card is pending',
    ]);
  });

  it('runs where nothing waits, and nothing more comes of the turn it ends', async () => {
    const app = await atWork(DRIVEN);
    app.send('c-1', '/compact', 'interrupt');
    app.pass(A_WHILE);
    expect(app.story()).toEqual([
      'the turn ends: interrupted',
      'waiting: /compact',
      'waiting: nothing',
      'c-1: /compact',
      COMPACTED,
    ]);
  });

  it('is typed into a terminal as soon as the turn has ended', async () => {
    const app = await atWork(TERMINAL);
    expect(app.send('c-1', '/compact', 'interrupt')).toEqual({ accepted: 'sent' });
    app.pass(A_WHILE);
    expect(app.story()).toEqual(['the turn ends: interrupted', 'c-1: /compact', COMPACTED]);
  });

  it.each([DRIVEN, TERMINAL])('runs at once in %s while nothing goes on', async (session) => {
    const app = await open(session);
    expect(app.send('c-1', '/compact', 'interrupt')).toEqual({ accepted: 'sent' });
    app.pass(A_WHILE);
    expect(app.story()).toEqual(['c-1: /compact', COMPACTED]);
  });

  it('is not a message, which starts its turn within the request', async () => {
    const app = await atWork(DRIVEN);
    expect(app.send('m-2', 'Look at the docs instead', 'interrupt')).toEqual({ accepted: 'sent' });
    app.pass(A_MOMENT);
    expect(app.story()).toEqual(['the turn ends: interrupted', 'a turn begins', 'm-2: Look at the docs instead']);
  });

  it('is refused where Stop is, at a card in a terminal, and one for the queue is not', async () => {
    const app = await atWork(TERMINAL, A_WHILE);
    const refusal = 'conflict: answer the prompt first';
    expect(app.ask('session.stop')).toBe(refusal);
    expect(app.send('c-1', '/compact', 'interrupt')).toBe(refusal);
    expect(app.send('c-2', '/compact', 'queue')).toEqual(queued('c-2'));
    app.pass(A_WHILE);
    expect(app.story()).toEqual(['waiting: /compact']);
  });
});

describe('words behind one of Codex’s that takes none', () => {
  it.each(['auto', 'queue', 'interrupt'] as const)('are refused in a message by %s, with nothing changed', async (mode) => {
    const app = await atWork(CODEX);
    expect(app.send('c-1', '/compact now', mode)).toBe('bad_request: /compact takes no argument');
    expect(app.story()).toEqual([]);
  });

  it('are left out when it runs now', async () => {
    const app = await open(CODEX);
    expect(app.ask('session.command', { name: 'compact', argument: 'now' }, 'c-1')).toEqual({});
    app.pass(A_WHILE);
    expect(app.story()).toEqual(['c-1: /compact', COMPACTED]);
  });
});
