/**
 * Two sessions that wait for the person, each at two requests at once, the way an agent does that
 * works on more than one thing. Their four requests reach further than the line that names them:
 * Codex asks for access to more of the computer, and for a whole folder beside the change it shows;
 * Claude Code asks for a command outside of its sandbox, and to call a connected tool. The running
 * mock serves them beside the sessions the unit tests know (`dataset.ts`).
 */
import type { Session, SessionEvent } from '../src/protocol/types';
import { APPROVE_OR_STOP, GRANTS, ONCE_OR_SESSION } from './approvalOptions';
import { minutes, session } from './fixtures';

const WEB = '/Users/me/dev/remote-control/web';
const DOCS = '/Users/me/dev/remote-control/docs';

const CODEX_TURN = { turn_id: 'asks-codex-turn', started_at: minutes(16) };
const CLAUDE_TURN = { turn_id: 'asks-claude-turn', started_at: minutes(18) };

export const askingSessions: Session[] = [
  session({
    session_id: 'ses-asks-codex',
    device_id: 'dev-mac',
    title: 'Run the web tests in a browser',
    cwd: WEB,
    agent: 'codex',
    model: 'gpt-5.4-codex',
    permission_mode: 'on-request',
    effort: 'medium',
    state: 'needs_approval',
    turn: CODEX_TURN,
    updated_at: minutes(15),
  }),
  session({
    session_id: 'ses-asks-claude',
    device_id: 'dev-mac',
    title: 'Track down the login failures',
    cwd: '/Users/me/dev/remote-control/gateway',
    permission_mode: 'default',
    state: 'needs_approval',
    turn: CLAUDE_TURN,
    updated_at: minutes(17),
  }),
];

/** What an asking session shows when it is opened, or undefined for any other. */
export function askingHistory(sessionId: string): SessionEvent[] | undefined {
  if (sessionId === 'ses-asks-codex') return codexAsks();
  return sessionId === 'ses-asks-claude' ? claudeAsks() : undefined;
}

function codexAsks(): SessionEvent[] {
  const { turn_id, started_at } = CODEX_TURN;
  // A request for access has no title beside its reason, so a device sends the reason as one.
  const access = 'Install the browser the tests need';
  const outside = 'The guide is outside of the folder this session may write to';
  return [
    { seq: 1, ts: started_at, kind: 'turn_started', turn_id, trigger: 'remote' },
    {
      seq: 2,
      ts: started_at + 200,
      kind: 'user_message',
      block_id: 'ac-u1',
      source: 'remote',
      text: 'Run the web tests in a real browser, and write down what they need.',
    },
    {
      seq: 3,
      ts: started_at + 4_000,
      kind: 'assistant_text',
      block_id: 'ac-a1',
      done: true,
      text: 'No browser is installed for them yet. I will fetch one, and say in the guide how that is done.',
    },
    {
      seq: 4,
      ts: started_at + 6_000,
      kind: 'approval',
      block_id: 'ac-access',
      request_id: 'req-asks-access',
      tool: 'Permissions',
      tool_kind: 'other',
      title: access,
      input: {
        cwd: WEB,
        reason: access,
        permissions: {
          network: { enabled: true },
          fileSystem: { read: null, write: ['/Users/me/Library/Caches/ms-playwright'] },
        },
      },
      options: GRANTS,
      status: 'pending',
    },
    {
      seq: 5,
      ts: started_at + 9_000,
      kind: 'approval',
      block_id: 'ac-folder',
      request_id: 'req-asks-folder',
      tool: 'Apply patch',
      tool_kind: 'edit',
      title: `${DOCS}/TESTING.md`,
      reason: outside,
      input: { reason: outside, grantRoot: DOCS },
      diff: {
        path: `${DOCS}/TESTING.md`,
        additions: 4,
        deletions: 1,
        patch: [
          '@@ -8,4 +8,7 @@',
          ' Run `npm test` for the unit tests.',
          ' ',
          '-The browser tests need a browser on the path.',
          '+The browser tests use a browser of their own. Fetch it once:',
          '+',
          '+    npx playwright install chromium',
          '+',
          ' They start the mock gateway themselves.',
          '',
        ].join('\n'),
      },
      options: APPROVE_OR_STOP,
      status: 'pending',
    },
  ];
}

function claudeAsks(): SessionEvent[] {
  const { turn_id, started_at } = CLAUDE_TURN;
  const database = 'Start a database for the tests';
  return [
    { seq: 1, ts: started_at, kind: 'turn_started', turn_id, trigger: 'remote' },
    {
      seq: 2,
      ts: started_at + 200,
      kind: 'user_message',
      block_id: 'al-u1',
      source: 'remote',
      text: 'Signing in fails now and then. Find out why, and open an issue for it.',
    },
    {
      seq: 3,
      ts: started_at + 5_000,
      kind: 'assistant_text',
      block_id: 'al-a1',
      done: true,
      text: 'It only fails against a real database, so I will start one. What I know so far can go into an issue already.',
    },
    {
      seq: 4,
      ts: started_at + 7_000,
      kind: 'approval',
      block_id: 'al-sandbox',
      request_id: 'req-asks-sandbox',
      tool: 'Bash',
      tool_kind: 'shell',
      title: 'docker compose up -d postgres',
      reason: database,
      input: {
        command: 'docker compose up -d postgres',
        description: database,
        dangerouslyDisableSandbox: true,
      },
      options: ONCE_OR_SESSION,
      status: 'pending',
    },
    {
      seq: 5,
      ts: started_at + 9_000,
      kind: 'approval',
      block_id: 'al-tool',
      request_id: 'req-asks-tool',
      tool: 'mcp__tracker__create_issue',
      tool_kind: 'mcp',
      title: 'create_issue',
      input: {
        project: 'gateway',
        title: 'Signing in fails now and then',
        body: 'After the clock jumps back, the refresh window comes out negative.\n\nSeen twice this week, only against a real database.',
        labels: ['auth', 'flaky'],
        notify_assignees: true,
      },
      options: ONCE_OR_SESSION,
      status: 'pending',
    },
  ];
}
