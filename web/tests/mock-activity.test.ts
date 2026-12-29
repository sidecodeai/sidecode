/**
 * A73 — a session's line as the mock gateway keeps it, so that what
 * `npm run dev:mock` shows is what a gateway would: read from the session's
 * events and nothing else, laid over the summary, and sent in a frame of its
 * own, at once when the agent asks or its turn ends, otherwise at most every
 * two seconds and the last change always. The fixtures give a list every kind
 * of line, every kind of quota, and an approval with and without its reason.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PACE_MS, SETTLE_MS, activityFeed } from '../mock/activity';
import { firstLine, replyText, stepText } from '../mock/activityText';
import { sessions as served } from '../mock/dataset';
import { codexAgent, deviceAgents, historyFor, offlineDevice, offlineSessions } from '../mock/fixtures';
import { afterDecision, sharedTurn, turnScript } from '../mock/script';
import { shellCall } from '../mock/shellCall';
import { useQuota } from '../src/stores/quota';
import type { ApprovalEvent, Session, SessionActivity, SessionEvent } from '../src/protocol/types';

const NOW = 1_798_000_000_000;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(NOW);
});

afterEach(() => {
  vi.useRealTimers();
});

/** An event without the fields every event has, for each kind there is. */
type Said<E = SessionEvent> = E extends SessionEvent ? Omit<E, 'seq' | 'ts'> : never;

const working = { ...served.find((s) => s.session_id === 'ses-push')! };

/** A session whose events are read as they come, and every line its frames carried, and when. */
function played(session: Session = { ...working }) {
  const frames: (SessionActivity | null)[] = [];
  const sentAt: number[] = [];
  const feed = activityFeed((changed) => {
    frames.push(changed.activity ?? null);
    sentAt.push(Date.now());
  });
  let seq = 0;
  const say = (...events: Said[]) => {
    for (const event of events) {
      seq += 1;
      feed.read(session, { ...event, seq, ts: Date.now() } as SessionEvent);
    }
  };
  return { session, frames, sentAt, feed, say, line: () => session.activity ?? null };
}

const started: Said = { kind: 'turn_started', turn_id: 't1', trigger: 'remote' };
const completed: Said = { kind: 'turn_completed', turn_id: 't1', stop_reason: 'completed', duration_ms: 1 };
const writing: Said = { kind: 'assistant_text', block_id: 'a1', delta: 'The', done: false };
const reply = (text: string): Said => ({ kind: 'assistant_text', block_id: 'a1', text, done: true });
const call = (id: string, title: string, over: object = {}): Said => ({
  kind: 'tool_call',
  block_id: id,
  tool: 'Bash',
  tool_kind: 'shell',
  title,
  status: 'running',
  started_at: Date.now(),
  ...over,
});
const approval = (over: object = {}): Said => ({
  kind: 'approval',
  block_id: 'ap1',
  request_id: 'r1',
  tool: 'Bash',
  tool_kind: 'shell',
  title: 'npm install',
  status: 'pending',
  options: [],
  ...over,
});
const question: Said = {
  kind: 'question',
  block_id: 'q1',
  request_id: 'r2',
  status: 'pending',
  questions: [{ id: 'q', prompt: 'Which one first?\nThe other waits.', options: [], multi: false, allow_text: true }],
};

describe('what a session is doing, from its events', () => {
  it('thinks from the start of a turn, and between two steps', () => {
    const { say, line } = played();
    say(started);
    expect(line()).toEqual({ kind: 'think', at: NOW });

    vi.advanceTimersByTime(1_000);
    say(call('t1', 'pytest tests/'));
    expect(line()).toEqual({ kind: 'step', tool_kind: 'shell', text: 'pytest tests/', at: NOW + 1_000 });

    vi.advanceTimersByTime(1_000);
    say(call('t1', 'pytest tests/', { status: 'succeeded' }));
    expect(line()).toEqual({ kind: 'think', at: NOW + 2_000 });
  });

  it('shows the call that started last of those that still run', () => {
    const { say, line } = played();
    say(started, call('t1', 'pytest tests/'), call('t2', 'src/app.ts', { tool_kind: 'edit' }));
    expect(line()).toMatchObject({ tool_kind: 'edit', text: 'app.ts' });

    // More output of the first call brings it no closer to the top.
    say(call('t1', 'pytest tests/', { output: '....' }));
    expect(line()).toMatchObject({ text: 'app.ts' });

    say(call('t2', 'src/app.ts', { tool_kind: 'edit', status: 'succeeded' }));
    expect(line()).toMatchObject({ text: 'pytest tests/' });
  });

  it('calls a command by what the agent says it is for, and by its first line otherwise', () => {
    const { say, line } = played();
    const command = 'cd web && npm test -- --run';
    say(started, call('t1', command, { input: { command, description: '\n Run the web tests \nand stop' } }));
    expect(line()).toEqual({
      kind: 'step',
      tool_kind: 'shell',
      text: 'Run the web tests',
      described: true,
      at: NOW,
    });

    for (const input of [{ command }, { command, description: ' \n' }, { command, description: 7 }]) {
      say(call('t1', command, { input }));
      expect(line()).toEqual({ kind: 'step', tool_kind: 'shell', text: 'npm test -- --run', at: NOW });
    }
    // Of any other tool it is an argument, the text of an issue to open say.
    say(call('t1', 'create_issue', { tool_kind: 'mcp', input: { description: 'The login test fails' } }));
    expect(line()).toEqual({ kind: 'step', tool_kind: 'mcp', text: 'create_issue', at: NOW });
  });

  it('writes while the answer streams, and leaves the answer when the turn ends', () => {
    const { say, line } = played();
    say(started, writing);
    expect(line()).toEqual({ kind: 'write', at: NOW });

    say(reply('**Found it:** two tests share one clock.\n\nMore below.'), completed);
    expect(line()).toEqual({ kind: 'reply', text: 'Found it: two tests share one clock.', at: NOW });
    // The state that follows is a second word on the same end.
    say({ kind: 'status', state: 'idle' });
    expect(line()).toMatchObject({ kind: 'reply' });
  });

  it('leaves nothing after a turn that said nothing', () => {
    const { say, line } = played();
    say(started, call('t1', 'ls'), { ...completed, stop_reason: 'interrupted' } as Said);
    expect(line()).toBeNull();
  });

  it('asks with the reason, without one with the command, and with a question’s first line', () => {
    const { say, line } = played();
    say(started, approval({ reason: 'Install the upgraded dependencies' }));
    expect(line()).toEqual({
      kind: 'ask',
      tool_kind: 'shell',
      text: 'Install the upgraded dependencies',
      at: NOW,
    });
    say(approval({ status: 'resolved' }), approval({ request_id: 'r3' }));
    expect(line()).toMatchObject({ kind: 'ask', text: 'npm install' });
    say(approval({ request_id: 'r3', status: 'resolved' }), question);
    expect(line()).toEqual({ kind: 'ask', text: 'Which one first?', at: NOW });
  });

  it('goes back to the step an approval was asked for beside', () => {
    const { say, line } = played();
    say(started, call('t1', 'pytest tests/'), approval());
    expect(line()).toMatchObject({ kind: 'ask' });
    say(approval({ status: 'resolved' }));
    expect(line()).toMatchObject({ kind: 'step', text: 'pytest tests/' });
  });

  it('says why a turn failed, once it has ended', () => {
    const { say, line } = played();
    say(started, { kind: 'error', message: 'The build failed.\nSee the log.' });
    expect(line()).toMatchObject({ kind: 'think' });
    say({ ...completed, stop_reason: 'error' } as Said);
    expect(line()).toEqual({ kind: 'failed', text: 'The build failed.', at: NOW });
    say({ kind: 'status', state: 'error' });
    expect(line()).toMatchObject({ kind: 'failed', text: 'The build failed.' });
  });

  it('keeps the vendor’s sentence out of a turn its usage limit ended', () => {
    const { say, line } = played();
    say(started, { kind: 'error', message: 'You have hit your limit' }, {
      ...completed,
      stop_reason: 'error',
      limit: { window_minutes: 300, resets_at: NOW + 60_000 },
    } as Said);
    expect(line()).toEqual({ kind: 'limit', resets_at: NOW + 60_000, at: NOW });
  });

  it('passes over what a sub-agent does', () => {
    const { say, line } = played();
    say(
      started,
      call('t1', 'Look for the clock', { tool_kind: 'subagent' }),
      call('t2', 'rg clock', { parent_block_id: 't1' }),
    );
    expect(line()).toMatchObject({ tool_kind: 'subagent', text: 'Look for the clock' });
  });

  it('gives a closed session no line, until something happens in it again', () => {
    const { say, feed, session, line } = played();
    say(started, reply('Done.'), completed);
    feed.forget(session);
    expect('activity' in session).toBe(false);
    say(started);
    expect(line()).toMatchObject({ kind: 'think' });
  });
});

describe('the words of a line', () => {
  it.each([
    ['shell', 'cd /Users/me/web && npm test\nnpm run lint', 'npm test'],
    ['shell', shellCall('cd /Users/me/web && npm test'), 'npm test'],
    ['shell', 'curl https://api.example.com/v1/items?key=1', 'curl api.example.com'],
    ['edit', 'src/auth/session.py', 'session.py'],
    ['read', '4 files in tests/ and auth/', '4 files in tests/ and auth/'],
    ['search', '"clock" in src/auth/clock.py', '"clock" in clock.py'],
    ['web', 'https://docs.example.com/guide/start', 'docs.example.com'],
    ['mcp', 'browser_open', 'browser_open'],
  ] as const)('says of a %s step %j', (kind, title, text) => {
    expect(stepText(kind, title)).toBe(text);
  });

  it.each([
    ['## Result\n\nAll green.', 'Result'],
    ['```\nnpm test\n```\n- **Fixed** the `clock` test', 'Fixed the clock test'],
    ['| a | b |\n| --- | --- |\n\nSee [the notes](https://example.com/x).', 'See the notes.'],
    ['\n\n', ''],
  ])('takes the first line %j says something in', (text, said) => {
    expect(replyText(text)).toBe(said);
  });

  it('keeps every line to 120 characters', () => {
    const line = firstLine('word '.repeat(60));
    expect(line).toHaveLength(120);
    expect(line.endsWith('…')).toBe(true);
  });
});

describe('the frame that says a line changed', () => {
  it('goes out at once when the agent asks and when its turn ends', () => {
    const { say, frames } = played();
    say(started);
    say(approval());
    expect(frames).toHaveLength(1);
    say(approval({ status: 'resolved' }), reply('Done.'), completed);
    expect(frames.map((line) => line?.kind)).toEqual(['ask', 'reply']);
    vi.runAllTimers();
    expect(frames).toHaveLength(2);
  });

  it('keeps steps two seconds apart and always sends the last of them', () => {
    const { say, frames } = played();
    say(started, call('t1', 'one'));
    expect(frames).toEqual([]);
    vi.advanceTimersByTime(SETTLE_MS);
    expect(frames).toMatchObject([{ text: 'one' }]);

    for (const title of ['two', 'three', 'four']) {
      vi.advanceTimersByTime(300);
      say(call(title, title));
    }
    vi.advanceTimersByTime(PACE_MS - 900 - 1);
    expect(frames).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(frames).toMatchObject([{ text: 'one' }, { text: 'four' }]);
    vi.runAllTimers();
    expect(frames).toHaveLength(2);
  });

  it('says nothing for more output of the same call, nor of a session that is gone', () => {
    const { say, feed, session, frames } = played();
    say(started, call('t1', 'one'));
    vi.advanceTimersByTime(SETTLE_MS);
    say(call('t1', 'one', { output: '....' }));
    vi.runAllTimers();
    expect(frames).toHaveLength(1);

    say(call('t2', 'two'));
    feed.forget(session);
    vi.runAllTimers();
    expect(frames).toHaveLength(1);
  });

  it('follows the scripted turn: steps, then its approval, which gives no reason', () => {
    const { feed, session, line, sentAt } = played();
    const lines: (SessionActivity | null)[] = [];
    turnScript({ text: 'Go' }, 'live-1').forEach((step, index) => {
      setTimeout(() => {
        feed.read(session, step.event(index + 1, Date.now()));
        lines.push(line());
      }, step.after);
    });
    vi.runAllTimers();

    expect(lines).toContainEqual(expect.objectContaining({ kind: 'step', text: 'session.py' }));
    expect(new Set(lines.map((shown) => shown?.kind))).toEqual(new Set(['think', 'write', 'step', 'ask']));
    expect(lines.at(-1)).toMatchObject({
      kind: 'ask',
      text: 'git commit -am "fix: isolate the auth clock"',
    });
    // Every two seconds, however fast the steps, and then at once for the approval.
    const gaps = sentAt.slice(1).map((at, index) => at - sentAt[index]!);
    expect(gaps.length).toBeGreaterThan(2);
    expect(gaps.slice(0, -1).filter((gap) => gap < PACE_MS)).toEqual([]);
  });

  it('hears the reason of an approval a terminal’s session relays', () => {
    const { frames, feed, session } = played();
    sharedTurn('Go', '1', true).forEach((step, index) =>
      feed.read(session, step.event(index + 1, Date.now())),
    );
    expect(frames.at(-1)).toMatchObject({ kind: 'ask', text: 'Print the channel attachment status' });
  });
});

describe('the decision on the approval a session starts with', () => {
  const asked = historyFor('ses-vite').find((e): e is ApprovalEvent => e.kind === 'approval')!;

  it.each([
    [true, ['think', 'step', 'think', 'reply'], 'That went through, and nothing else had to change.'],
    [false, ['think', 'reply'], 'I left everything as it was. Tell me how you want to go on.'],
  ])('allowed %s, ends the turn the way a device would', (allowed, kinds, text) => {
    const { say, feed, session, line } = played();
    say(started, asked);
    const lines: (string | undefined)[] = [];
    const decided = { ...asked, status: 'resolved' } as SessionEvent;
    [decided, ...afterDecision(asked, 't1', allowed).map((step) => step.event(9, NOW))].forEach((event) => {
      feed.read(session, event);
      if (lines.at(-1) !== line()?.kind) lines.push(line()?.kind);
    });
    expect(lines).toEqual(kinds);
    expect(line()).toEqual({ kind: 'reply', text, at: NOW });
  });
});

describe('the lines the mock starts with', () => {
  /** What the gateway read before the app came, for one session of the mock. */
  const seeded = (sessionId: string): SessionActivity | null => {
    const session = { ...served.find((s) => s.session_id === sessionId)! };
    activityFeed(() => undefined).seed(session, historyFor(sessionId));
    return session.activity ?? null;
  };

  it.each([
    ['ses-flaky', { kind: 'think' }],
    ['ses-vite', { kind: 'ask', tool_kind: 'shell', text: 'Install the upgraded dependencies' }],
    ['ses-answer', { kind: 'ask', text: 'Which migration should run first?' }],
    ['ses-codex-shared', { kind: 'step', tool_kind: 'shell', text: 'npm run typecheck' }],
    ['ses-shared', { kind: 'reply', text: 'Documented the handshake in §11. Anything typed here also reaches the terminal.' }],
    ['ses-attach', { kind: 'reply', text: 'Sweep finished. Two endpoints regressed by more than 5%.' }],
    ['ses-crash', { kind: 'failed', text: 'the CLI exited with 1' }],
    ['ses-limit', { kind: 'limit' }],
    ['ses-asleep', { kind: 'reply' }],
    // The laptop's lid closed on it: the step is the last thing heard, not what it does now.
    ['ses-asleep-working', { kind: 'step', tool_kind: 'edit', text: 'pairing.md' }],
  ])('gives %s its line', (sessionId, line) => {
    expect(seeded(sessionId)).toMatchObject(line);
  });

  it.each(['ses-push', 'ses-exited', 'ses-archived'])('gives %s none', (sessionId) => {
    expect(seeded(sessionId)).toBeNull();
  });
});

describe('the quotas the mock’s devices answer with', () => {
  /** What is left of each window that covers everything, per account, as the rings draw it. */
  const left = (deviceId: string, agent: string): number[][] => {
    useQuota.getState().keep(deviceId, deviceAgents[deviceId] ?? []);
    const accounts = useQuota.getState().readings[deviceId]!.accounts;
    return accounts
      .filter((account) => account.agent === agent)
      .map((account) => account.windows.filter((w) => w.scope === undefined).map((w) => w.left));
  };

  afterEach(() => useQuota.getState().reset());

  it('has an account with two rings, one with a single ring, and one with 3% left', () => {
    expect(left('dev-mac', 'claude')).toEqual([[0.84, 0.46]]);
    expect(left('dev-mac', 'grok')).toEqual([[0.62]]);
    expect(left('dev-mac', 'codex')).toEqual([[0.03, 0.88]]);
    expect(codexAgent.accounts?.[0]?.limits?.[0]?.used_percent).toBe(97);
  });

  it('has a key, which has no allowance, and a reading that failed', () => {
    expect(left('dev-mac', 'pi')).toEqual([[0.84, 0.46], []]);
    expect(left('dev-ci', 'codex')).toEqual([[]]);
    const failed = useQuota.getState().readings['dev-ci']!.accounts.find((a) => a.agent === 'codex');
    expect(failed?.error).toBe('Codex shared daemon is not running');
  });

  it('has a device that is offline, with its accounts and nothing of what is left of them', () => {
    expect(offlineDevice.online).toBe(false);
    expect(offlineSessions.every((s) => s.device_id === offlineDevice.device_id)).toBe(true);
    const accounts = offlineDevice.agents.flatMap((agent) => agent.accounts ?? []);
    expect(accounts.length).toBeGreaterThan(0);
    expect(accounts.every((account) => account.limits === undefined)).toBe(true);
    expect(deviceAgents[offlineDevice.device_id]).toBeUndefined();
  });
});
