/**
 * The scripted live turn the mock gateway plays back: thinking, streamed text,
 * tool calls with live output, an approval and a question.
 */
import type { ApprovalEvent, SessionEvent } from '../src/protocol/types';
import { ONCE_ONLY, ONCE_OR_SESSION, ONCE_SESSION_OR_ALWAYS } from './approvalOptions';
import { claudeReports } from './claudeCommands';
import { shellCall } from './shellCall';
import type { Said } from './turns';

export interface Step {
  after: number;
  event: (seq: number, ts: number) => SessionEvent;
}

const THINKING = [
  'The failure only shows up on CI, so the shared state is probably ',
  'a module-level clock. Let me reproduce with a repeat count first ',
  'and then look at how the session lock is acquired.',
];

const ANSWER = [
  'Reproducing first — the refresh test shares a module-level clock, ',
  'so a scheduled expiry can leak between tests.',
];

const CLOSING = [
  'Each test now gets its own frozen clock and refresh is guarded by ',
  'the session lock. Re-running the suite 100× to confirm.',
];

/** The agent's last words once it has done what it set out to do. */
export const FINISHED =
  'Done. `auth/session.py` now takes an injectable clock and the refresh path holds the session lock:\n\n```python\nwith self._lock:\n    if self._expired(token):\n        raise TokenExpired(token)\n    return self._rotate(token)\n```\n\n100 consecutive runs are green, and `docs/flake-rate.png` shows the way there; `logs/tests.log` has every test of them.';

const LIVE_OUTPUT = [
  '.....................',
  '............... 42%\n',
  '............................. 72%\n',
  '72 passed in 38.02s\n',
];

/**
 * Amendment A12: the device echoes the `session.send` request id as the
 * `user_message` block id. `blockId` is that id; a turn the device started
 * itself, such as a `first_message`, still mints one and exercises the app's
 * fallback. The echo lags by ECHO_DELAY_MS, the way a real round trip does.
 */
export const ECHO_DELAY_MS = 400;

/**
 * The ids of one run of the scripted turn. Every run has its own, kept through
 * the steps after its approval and its question, so a later turn in the same
 * session never reuses or reopens an earlier one's blocks, approval or question.
 */
export function turnIds(run: string) {
  return {
    turn: `turn-${run}`,
    block: (name: string) => `blk-${name}-${run}`,
    approval: `req-${run}-approval`,
    question: `req-${run}-question`,
  };
}

/** A tool call as the device reported it while it ran, before anything was known of its end. */
export function whileRunning(event: SessionEvent): SessionEvent {
  if (event.kind !== 'tool_call') return event;
  const { seq, ts, kind, block_id, tool, tool_kind, title, input } = event;
  return { seq, ts, kind, block_id, tool, tool_kind, title, input, status: 'running', started_at: ts };
}

export function turnScript({ text, blockId, attachments = [] }: Said, run: string): Step[] {
  const ids = turnIds(run);
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };
  /** A call that is seen running for `ms` before `ended` says how it went. */
  const call = (ms: number, ended: Step['event']) => {
    push(100, (seq, ts) => whileRunning(ended(seq, ts)));
    push(ms, ended);
  };

  push(0, (seq, ts) => ({ seq, ts, kind: 'turn_started', turn_id: ids.turn, trigger: 'remote' }));
  push(ECHO_DELAY_MS, (seq, ts) => ({
    seq,
    ts,
    kind: 'user_message',
    block_id: blockId ?? `u-${ts}`,
    source: 'remote',
    text,
    ...(attachments.length > 0 ? { attachments } : {}),
  }));
  push(120, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));

  THINKING.forEach((delta, index) => {
    push(240, (seq, ts) => ({ seq, ts, kind: 'thinking', block_id: ids.block('think'), delta, done: false }));
    void index;
  });
  push(200, (seq, ts) => ({
    seq,
    ts,
    kind: 'thinking',
    block_id: ids.block('think'),
    text: THINKING.join(''),
    done: true,
    duration_ms: 12_000,
  }));

  ANSWER.forEach((delta) => {
    push(180, (seq, ts) => ({ seq, ts, kind: 'assistant_text', block_id: ids.block('text'), delta, done: false }));
  });
  push(160, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: ids.block('text'),
    text: ANSWER.join(''),
    done: true,
  }));

  push(200, (seq, ts) => ({
    seq,
    ts,
    kind: 'todos',
    items: [
      { id: 'td1', text: 'Reproduce the flake locally', status: 'completed' },
      { id: 'td2', text: 'Isolate the shared clock', status: 'in_progress' },
      { id: 'td3', text: 'Guard the refresh path with the session lock', status: 'pending' },
      { id: 'td4', text: 'Re-run the suite 100 times', status: 'pending' },
    ],
  }));

  call(400, (seq, ts) => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: ids.block('read'),
    tool: 'Read',
    tool_kind: 'read',
    title: '4 files in tests/ and auth/',
    status: 'succeeded',
    started_at: ts - 1_200,
    ended_at: ts,
    duration_ms: 1_200,
    input: { paths: ['tests/test_auth.py', 'tests/conftest.py', 'auth/session.py', 'auth/clock.py'] },
    output: 'tests/test_auth.py (218 lines)\ntests/conftest.py (44 lines)\nauth/session.py (312 lines)\nauth/clock.py (27 lines)',
  }));

  call(900, (seq, ts) => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: ids.block('bash-1'),
    tool: 'Bash',
    tool_kind: 'shell',
    title: 'pytest -k refresh --count 20',
    status: 'failed',
    started_at: ts - 6_400,
    ended_at: ts,
    duration_ms: 6_400,
    summary: '2 failed',
    input: { command: 'pytest -k refresh --count 20' },
    output:
      'FAILED tests/test_auth.py::test_refresh_flow - AssertionError: token expired\nFAILED tests/test_auth.py::test_refresh_flow - AssertionError: token expired\n2 failed, 18 passed in 6.40s',
  }));

  call(500, (seq, ts) => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: ids.block('edit-1'),
    tool: 'Edit',
    tool_kind: 'edit',
    title: 'auth/session.py',
    status: 'succeeded',
    started_at: ts - 400,
    ended_at: ts,
    duration_ms: 400,
    diff: {
      path: 'auth/session.py',
      additions: 12,
      deletions: 4,
      patch: `--- a/auth/session.py
+++ b/auth/session.py
@@ -41,10 +41,18 @@ class SessionStore:
-    _clock = time.monotonic
-
-    def refresh(self, token: str) -> Token:
-        if self._expired(token):
-            raise TokenExpired(token)
+    def __init__(self, clock: Clock | None = None) -> None:
+        self._clock = clock or SystemClock()
+        self._lock = threading.RLock()
+
+    def refresh(self, token: str) -> Token:
+        with self._lock:
+            if self._expired(token):
+                raise TokenExpired(token)
+            return self._rotate(token)`,
    },
  }));

  call(300, (seq, ts) => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: ids.block('edit-2'),
    tool: 'Edit',
    tool_kind: 'edit',
    title: 'tests/conftest.py',
    status: 'succeeded',
    started_at: ts - 300,
    ended_at: ts,
    duration_ms: 300,
    diff: {
      path: 'tests/conftest.py',
      additions: 8,
      deletions: 1,
      patch: `--- a/tests/conftest.py
+++ b/tests/conftest.py
@@ -1,5 +1,12 @@
-import pytest
+import pytest
+
+from auth.clock import FrozenClock
+
+
+@pytest.fixture
+def frozen_clock():
+    return FrozenClock(start=0.0)`,
    },
  }));

  CLOSING.forEach((delta) => {
    push(200, (seq, ts) => ({ seq, ts, kind: 'assistant_text', block_id: ids.block('text-2'), delta, done: false }));
  });
  push(160, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: ids.block('text-2'),
    text: CLOSING.join(''),
    done: true,
  }));

  push(220, (seq, ts) => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: ids.block('bash-live'),
    tool: 'Bash',
    tool_kind: 'shell',
    title: 'pytest tests/test_auth.py --count 100 -q',
    status: 'running',
    started_at: ts,
    input: { command: 'pytest tests/test_auth.py --count 100 -q' },
    output: '',
  }));

  let live = '';
  LIVE_OUTPUT.forEach((chunk) => {
    push(700, (seq, ts) => {
      live += chunk;
      return {
        seq,
        ts,
        kind: 'tool_call',
        block_id: ids.block('bash-live'),
        tool: 'Bash',
        tool_kind: 'shell',
        title: 'pytest tests/test_auth.py --count 100 -q',
        status: 'running',
        started_at: ts - 2_000,
        input: { command: 'pytest tests/test_auth.py --count 100 -q' },
        output: live,
      };
    });
  });

  push(600, (seq, ts) => ({
    seq,
    ts,
    kind: 'approval',
    block_id: ids.block('approval'),
    request_id: ids.approval,
    tool: 'Bash',
    tool_kind: 'shell',
    title: 'git commit -am "fix: isolate the auth clock"',
    status: 'pending',
    input: { command: 'git commit -am "fix: isolate the auth clock"' },
    options: ONCE_OR_SESSION,
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'needs_approval' }));

  return steps;
}

/** Emitted once the approval of run `run` is allowed. */
export function afterApproval(run: string): Step[] {
  const ids = turnIds(run);
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };

  push(100, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));
  push(400, (seq, ts) => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: ids.block('bash-live'),
    tool: 'Bash',
    tool_kind: 'shell',
    title: 'pytest tests/test_auth.py --count 100 -q',
    status: 'succeeded',
    started_at: ts - 40_000,
    ended_at: ts,
    duration_ms: 40_000,
    summary: '100 passed',
    output: '100 passed in 41.10s\n',
  }));
  push(400, (seq, ts) => ({
    seq,
    ts,
    kind: 'question',
    block_id: ids.block('question'),
    request_id: ids.question,
    status: 'pending',
    questions: [
      {
        id: 'q1',
        prompt: 'Should I also backport the fix to the release branch?',
        options: [
          { id: 'yes', label: 'Yes, open a cherry-pick', description: 'Creates a branch from release/1.4' },
          { id: 'no', label: 'No, main only' },
        ],
        multi: false,
        allow_text: true,
      },
    ],
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'needs_input' }));

  return steps;
}

/** Emitted once the question of run `run` is answered: the turn finishes. */
export function afterAnswer(run: string): Step[] {
  const ids = turnIds(run);
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };

  push(100, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));
  push(300, (seq, ts) => ({
    seq,
    ts,
    kind: 'todos',
    items: [
      { id: 'td1', text: 'Reproduce the flake locally', status: 'completed' },
      { id: 'td2', text: 'Isolate the shared clock', status: 'completed' },
      { id: 'td3', text: 'Guard the refresh path with the session lock', status: 'completed' },
      { id: 'td4', text: 'Re-run the suite 100 times', status: 'completed' },
    ],
  }));
  push(300, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: ids.block('text-3'),
    done: true,
    text: FINISHED,
  }));
  push(200, (seq, ts) => ({
    seq,
    ts,
    kind: 'turn_completed',
    turn_id: ids.turn,
    stop_reason: 'completed',
    duration_ms: 68_000,
    usage: {
      input_tokens: 44_100,
      output_tokens: 11_300,
      total_tokens: 55_400,
      context_used: 66_000,
      context_window: 200_000,
      cost_usd: 0.51,
    },
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'idle' }));

  return steps;
}

/** What an agent says that was not allowed to do something. */
const LEFT_AS_IT_WAS = 'I left everything as it was. Tell me how you want to go on.';

const backToWork: Step = {
  after: 100,
  event: (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }),
};

/** The agent's last words of a turn, `after` that long, and the end of it. */
const lastWords = (text: string, block_id: string, turn_id: string, after: number): Step[] => [
  { after, event: (seq, ts) => ({ seq, ts, kind: 'assistant_text', block_id, done: true, text }) },
  {
    after: after + 200,
    event: (seq, ts) => ({
      seq,
      ts,
      kind: 'turn_completed',
      turn_id,
      stop_reason: 'completed',
      duration_ms: after + 200,
    }),
  },
  { after: after + 220, event: (seq, ts) => ({ seq, ts, kind: 'status', state: 'idle' }) },
];

/** Emitted once the approval of run `run` is refused: the turn ends without the command. */
export function afterRefusal(run: string): Step[] {
  const ids = turnIds(run);
  return [backToWork, ...lastWords(LEFT_AS_IT_WAS, ids.block('text-refused'), ids.turn, 800)];
}

/** The call that an allowed request was for, while it runs and once it has ended. */
function allowedCall({ block_id, tool, tool_kind, title, input, diff }: ApprovalEvent): Step[] {
  // Access is given and not used up: what the agent does with it are calls of their own.
  if (input?.permissions !== undefined) return [];
  const ended = (seq: number, ts: number): SessionEvent => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: `${block_id}-run`,
    tool,
    tool_kind,
    title,
    input,
    diff,
    status: 'succeeded',
    started_at: ts - 4_000,
    ended_at: ts,
    duration_ms: 4_000,
  });
  return [
    { after: 300, event: (seq, ts) => whileRunning(ended(seq, ts)) },
    { after: 4_300, event: ended },
  ];
}

/**
 * What follows the decision on an approval no scripted turn waits at, one a
 * session holds when the mock starts: the call runs and its turn ends, or the
 * turn ends without it. While the turn waits at another card, `waits`, only the
 * call runs, and that card's decision ends the turn.
 */
export function afterDecision(asked: ApprovalEvent, turnId: string, allowed: boolean, waits = false): Step[] {
  const call = allowed ? allowedCall(asked) : [];
  if (waits) return call;
  const then = `${asked.block_id}-then`;
  const end = allowed
    ? lastWords('That went through, and nothing else had to change.', then, turnId, 5_000)
    : lastWords(LEFT_AS_IT_WAS, then, turnId, 800);
  return [backToWork, ...call, ...end];
}

/**
 * Amendment A10: a short turn inside a session shared with a live terminal.
 * The user message is emitted by the server, because only it knows whether the
 * device could inject the text or had to hold it.
 */
/** The first few words of a prompt, quoted, for the mock's own narration. */
function words(text: string, count: number): string {
  const parts = text.split(/\s+/).filter(Boolean);
  const head = parts.slice(0, count).join(' ');
  return `"${head}${parts.length > count ? '…' : ''}"`;
}

export function sharedTurn(prompt: string, nonce: string, withApproval: boolean): Step[] {
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };

  push(0, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));
  push(60, (seq, ts) => ({
    seq,
    ts,
    kind: 'turn_started',
    turn_id: `shared-${nonce}`,
    trigger: 'remote',
  }));
  const opening = 'Reading the channel registration on the running CLI';
  push(700, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: `sh-a-${nonce}`,
    done: false,
    delta: opening,
  }));
  push(600, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: `sh-a-${nonce}`,
    done: true,
    text: `${opening} — the session id matches, so ${words(prompt, 6)} arrived as a prompt.`,
  }));

  if (withApproval) {
    push(700, (seq, ts) => ({
      seq,
      ts,
      kind: 'approval',
      block_id: `sh-ap-${nonce}`,
      request_id: `req-shared-${nonce}`,
      tool: 'Bash',
      tool_kind: 'shell',
      title: 'rc-client channel --status',
      // A73: the relay's description, which says why it asks.
      reason: 'Print the channel attachment status',
      // A10 §5.7: the relay hands over exactly these three fields, no diff.
      input: {
        tool_name: 'Bash',
        description: 'Print the channel attachment status',
        input_preview: 'rc-client channel --status',
      },
      status: 'pending',
      options: ONCE_ONLY,
    }));
    push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'needs_approval' }));
    return steps;
  }

  push(400, (seq, ts) => ({
    seq,
    ts,
    kind: 'turn_completed',
    turn_id: `shared-${nonce}`,
    stop_reason: 'completed',
    duration_ms: 1_800,
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'idle' }));
  return steps;
}

/** Emitted once a relayed permission request is answered from an app. */
export function sharedAfterApproval(nonce: string, allowed: boolean): Step[] {
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };

  push(120, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));
  push(500, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: `sh-a2-${nonce}`,
    done: true,
    text: allowed
      ? 'The channel reports one attached session and no pending injections.'
      : 'Skipped the status command. Run `rc-client channel --status` in the terminal instead.',
  }));
  push(400, (seq, ts) => ({
    seq,
    ts,
    kind: 'turn_completed',
    turn_id: `shared-${nonce}`,
    stop_reason: 'completed',
    duration_ms: 3_400,
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'idle' }));
  return steps;
}

/* ------------------------------------------------------ A11 shared Codex */

export interface CodexTurnOptions {
  /** The turn the events belong to: the live one when steering, a new one otherwise. */
  turnId: string;
  /** True when the prompt reached a turn that was already running. */
  steered: boolean;
  /** Whether this turn ends on a permission request rather than completing. */
  withApproval: boolean;
}

/**
 * Amendment A11: a turn on a Codex thread the device shares with a live TUI
 * through the app-server daemon. Steering joins the running turn instead of
 * starting one, and a command approval offers all four daemon decisions.
 */
export function codexSharedTurn(prompt: string, nonce: string, options: CodexTurnOptions): Step[] {
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };

  if (!options.steered) {
    push(0, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));
    push(60, (seq, ts) => ({
      seq,
      ts,
      kind: 'turn_started',
      turn_id: options.turnId,
      trigger: 'remote',
    }));
  }

  const block = `cx-a-${nonce}`;
  const opening = options.steered
    ? 'Folding that into the running turn'
    : 'Resuming the thread on the daemon';
  push(600, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: block,
    done: false,
    delta: opening,
  }));
  push(500, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: block,
    done: true,
    text: `${opening} — the TUI sees the same stream, so ${words(prompt, 6)} is on the transcript there too.`,
  }));

  if (options.withApproval) {
    push(700, (seq, ts) => ({
      seq,
      ts,
      kind: 'approval',
      block_id: `cx-ap-${nonce}`,
      request_id: `req-codex-${nonce}`,
      tool: 'shell',
      tool_kind: 'shell',
      title: shellCall('npm run typecheck'),
      // A11 §5.7: commands carry the daemon's own command payload.
      input: {
        command: shellCall('npm run typecheck'),
        cwd: '/Users/me/dev/remote-control/web',
        command_actions: [{ type: 'unknown', command: 'npm run typecheck' }],
      },
      status: 'pending',
      options: ONCE_SESSION_OR_ALWAYS,
    }));
    push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'needs_approval' }));
    return steps;
  }

  push(400, (seq, ts) => ({
    seq,
    ts,
    kind: 'turn_completed',
    turn_id: options.turnId,
    stop_reason: 'completed',
    duration_ms: 2_100,
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'idle' }));
  return steps;
}

/** Emitted once a Codex permission request is answered from an app. */
export function codexSharedAfterApproval(
  nonce: string,
  turnId: string,
  allowed: boolean,
): Step[] {
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };

  push(120, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));
  push(500, (seq, ts) => ({
    seq,
    ts,
    kind: 'tool_call',
    block_id: `cx-t-${nonce}`,
    tool: 'shell',
    tool_kind: 'shell',
    title: shellCall('npm run typecheck'),
    status: allowed ? 'succeeded' : 'cancelled',
    started_at: ts - 4_200,
    ended_at: ts,
    duration_ms: 4_200,
    input: { command: shellCall('npm run typecheck'), cwd: '/Users/me/dev/remote-control/web' },
    output: allowed ? '> tsc --noEmit\n\nFound 0 errors.\n' : '',
  }));
  push(500, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: `cx-a2-${nonce}`,
    done: true,
    text: allowed
      ? '`tsc --noEmit` is clean. The same output scrolled past in the terminal.'
      : 'Skipped the typecheck. Run `npm run typecheck` in the terminal when you are ready.',
  }));
  push(400, (seq, ts) => ({
    seq,
    ts,
    kind: 'turn_completed',
    turn_id: turnId,
    stop_reason: 'completed',
    duration_ms: 7_200,
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'idle' }));
  return steps;
}

/* ------------------------------------------------------- slash commands (A27) */

/** What a command printed, and the few words of it that stand beside its name. */
export interface Printed {
  output: string;
  summary?: string;
}

/**
 * What a terminal would have printed for the read-only commands. The device
 * turns each into a `tool_call` block — `tool_kind: "other"`, `tool` and
 * `title` the command itself — because that is where long output belongs
 * (PROTOCOL.md §6.3, `fixtures/events/tool_call.command.json`).
 */
const CODEX_REPORTS: Record<string, Printed> = {
  status: {
    output: [
      'Model: gpt-5.4-codex · reasoning high · speed Fast',
      'Approval: on-request · sandbox workspace-write',
      'Directory: /Users/me/dev/remote-control/web',
      'Tokens: 48,200 used of 200,000 (24%)',
    ].join('\n'),
    summary: '24% of the context used',
  },
  usage: {
    output: [
      'Plan: Pro',
      '5-hour window: 38% used, resets 14:20',
      'Weekly window: 12% used, resets Thu 09:00',
    ].join('\n'),
    summary: '38% of the 5-hour window used',
  },
  skills: {
    output: ['pdf-tables — extract tables from a PDF', 'sql-review — review a migration'].join('\n'),
    summary: '2 skills',
  },
  hooks: {
    output: ['SessionStart — scripts/announce.sh', 'PreToolUse — scripts/guard.py'].join('\n'),
    summary: '2 hooks',
  },
  mcp: {
    output: ['playwright — 14 tools, connected', 'sqlite — 6 tools, connected'].join('\n'),
    summary: '2 servers',
  },
};

const REPORTS: Record<string, Readonly<Record<string, Printed>>> = { codex: CODEX_REPORTS, claude: claudeReports };

/** What the agents answer in prose, by command. */
const COMMAND_ANSWER: Record<string, (argument?: string) => string> = {
  review: (argument) =>
    argument
      ? `Reviewed the working tree with your instructions in mind (${argument}). One finding: the retry loop in \`gateway/link.py\` re-enters before the backoff timer is cleared.`
      : 'Reviewed the working tree. One finding: `gateway/link.py` re-enters the retry loop before the backoff timer is cleared.',
  init: () =>
    'Wrote `AGENTS.md`: the layout, how to run the tests, and the two rules this repository enforces on every change.',
  usage: () => 'You are using your subscription. The 5-hour window is 38% used, and the week 12%.',
};

/**
 * A27 — running one slash command. The echo comes first, under the request's
 * own id, and then the outcome the command calls for: a `notice` for a state
 * change, a `tool_call` block for what a terminal would have printed, and an
 * ordinary turn for a command the agent answers in prose. A Grok command may
 * legitimately answer nothing at all — `/context` renders in its own pager —
 * so the echo is the whole of it.
 */
export function commandScript(
  agent: string,
  name: string,
  argument: string | undefined,
  blockId: string,
): Step[] {
  const steps: Step[] = [];
  let at = 0;
  const push = (delay: number, event: Step['event']) => {
    at += delay;
    steps.push({ after: at, event });
  };
  const nonce = String(Date.now()).slice(-6);

  push(0, (seq, ts) => ({
    seq,
    ts,
    kind: 'user_message',
    block_id: blockId,
    source: 'remote',
    text: argument ? `/${name} ${argument}` : `/${name}`,
  }));

  if (name === 'compact') {
    push(900, (seq, ts) => ({
      seq,
      ts,
      kind: 'notice',
      level: 'info',
      text: 'Context was compacted; earlier turns are summarised.',
    }));
    return steps;
  }

  const printed = REPORTS[agent]?.[name];
  if (printed) {
    push(500, (seq, ts) => ({
      seq,
      ts,
      kind: 'tool_call',
      block_id: `cmd-${nonce}`,
      tool: `/${name}`,
      tool_kind: 'other',
      title: `/${name}`,
      status: 'succeeded',
      started_at: ts - 200,
      ended_at: ts,
      duration_ms: 200,
      output: printed.output,
      ...(printed.summary ? { summary: printed.summary } : {}),
    }));
    return steps;
  }

  // Grok renders `/context` in its own pager, so nothing reaches the transport.
  if (agent === 'grok' && name === 'context') return steps;

  const answer =
    COMMAND_ANSWER[name]?.(argument) ??
    (argument
      ? `Ran \`/${name}\` with "${argument}".`
      : `Ran \`/${name}\`. Nothing needed changing.`);
  const turnId = `cmd-turn-${nonce}`;
  push(200, (seq, ts) => ({ seq, ts, kind: 'turn_started', turn_id: turnId, trigger: 'remote' }));
  push(60, (seq, ts) => ({ seq, ts, kind: 'status', state: 'running' }));
  push(500, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: `cmd-a-${nonce}`,
    delta: answer,
    done: false,
  }));
  push(300, (seq, ts) => ({
    seq,
    ts,
    kind: 'assistant_text',
    block_id: `cmd-a-${nonce}`,
    text: answer,
    done: true,
  }));
  push(200, (seq, ts) => ({
    seq,
    ts,
    kind: 'turn_completed',
    turn_id: turnId,
    stop_reason: 'completed',
    duration_ms: 1_060,
  }));
  push(20, (seq, ts) => ({ seq, ts, kind: 'status', state: 'idle' }));
  return steps;
}
