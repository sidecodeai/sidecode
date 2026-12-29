/**
 * What a row of steps says: a sentence with the files, commands or tools in it,
 * and a count, a time or a failure after it. `docs/DESIGN.md` § "The timeline".
 */
import { afterEach, describe, expect, it } from 'vitest';
import { nowWords, stepWords, thingOf } from '../src/features/chat/stepWords';
import { rowBuilder, type StepsRow } from '../src/features/chat/timelineRows';
import { useSettings } from '../src/stores/settings';
import { applyEvent, emptyTimeline } from '../src/stores/timeline';
import type { SessionEvent, ToolCallEvent } from '../src/protocol/types';
import { asked, thought, timelineOf, tool } from './timelineItems';

afterEach(() => useSettings.setState({ language: 'en' }));

const NONE: ReadonlySet<string> = new Set();

/** The rows of steps as they read; a failure is marked, and so is what a hover adds. */
function read(...events: Record<string, unknown>[]): string[] {
  const { rows } = rowBuilder()({ timeline: timelineOf(...events), detail: 'simple', turnSince: null, kept: NONE });
  return rows.filter((row): row is StepsRow => row.kind === 'steps').map(({ group, steps }) => sentence(stepWords(group, steps)));
}

function sentence({ template, parts, extras }: ReturnType<typeof stepWords>): string {
  const words = template.replace(/\{(\w+)\}/g, (_, name: string) => {
    const part = parts[name as keyof typeof parts];
    return typeof part === 'object' ? part.name : String(part);
  });
  return [words, ...extras.map(({ text, bad }) => (bad ? `!${text}` : text))].join(' · ');
}

const inChinese = (): void => {
  useSettings.setState({ language: 'zh-Hans' });
};

describe('files', () => {
  it('are named while there are two of them, and counted beyond', () => {
    const files = ['auth/session.py', 'conftest.py', 'clock.py', 'tokens.py'].map((path, i) => tool(`r${i}`, 'read', path));
    expect(read(files[0]!)).toEqual(['Read session.py']);
    expect(read(files[0]!, files[1]!)).toEqual(['Read session.py and conftest.py']);
    expect(read(...files)).toEqual(['Read session.py and 3 more files']);
    inChinese();
    expect(read(...files)).toEqual(['读了 session.py 等 4 个文件']);
  });

  it('are each one file however often they were read', () => {
    expect(read(tool('r1', 'read', 'a.py'), tool('r2', 'read', 'a.py'), tool('r3', 'read', 'a.py'))).toEqual(['Read a.py']);
  });

  it('of one name are told apart by their folders', () => {
    expect(read(tool('r1', 'read', 'web/src/index.ts'), tool('r2', 'read', 'gateway/index.ts'))).toEqual([
      'Read src/index.ts and gateway/index.ts',
    ]);
  });

  it('that a device only counted are counted', () => {
    // Codex names the first file a patch changes and counts the others.
    const patch = tool('p1', 'edit', 'a.py +2 more', { diff: { path: 'a.py', additions: 9, deletions: 4 } });
    expect(read(patch)).toEqual(['Edited a.py and 2 more files · +9 −4']);
    expect(read(tool('r1', 'read', 'src/a.py +1 more'))).toEqual(['Read a.py and 1 more']);
    inChinese();
    expect(read(patch)).toEqual(['改了 a.py 等 3 个文件 · +9 −4']);
    expect(read(tool('r1', 'read', 'src/a.py +1 more'))).toEqual(['读了 a.py 等 2 个文件']);
  });

  it('that a device only counted add up over the steps of a row', () => {
    const several = tool('r1', 'read', 'src/a.py +2 more');
    expect(read(several, tool('r2', 'read', 'b.py +1 more'), tool('r3', 'read', 'c.py'))).toEqual(['Read a.py and 5 more files']);
    expect(read(tool('r2', 'read', 'c.py'), several)).toEqual(['Read c.py and 3 more files']);
    // One title twice is the same files read again.
    expect(read(several, tool('r2', 'read', 'src/a.py +2 more'))).toEqual(['Read a.py and 2 more files']);
    inChinese();
    expect(read(several, tool('r2', 'read', 'b.py +1 more'), tool('r3', 'read', 'c.py'))).toEqual(['读了 a.py 等 6 个文件']);
  });

  it('may be called like a count themselves', () => {
    const input = { file_path: '/dev/orbit/notes +2 more' };
    expect(read(tool('r1', 'read', 'notes +2 more', { input }))).toEqual(['Read notes +2 more']);
    const diff = { path: 'notes +2 more', additions: 1, deletions: 0 };
    expect(read(tool('e1', 'edit', 'notes +2 more +1 more', { diff }))).toEqual(['Edited notes +2 more and 1 more · +1 −0']);
  });

  it('changed say how much, all of them together', () => {
    const edits = [
      tool('e1', 'edit', 'conftest.py', { diff: { path: 'conftest.py', additions: 8, deletions: 1 } }),
      tool('e2', 'edit', 'session.py', { diff: { path: 'session.py', additions: 12, deletions: 4 } }),
    ];
    expect(read(...edits)).toEqual(['Edited conftest.py and session.py · +20 −5']);
  });

  it('go by the verb of most of the steps', () => {
    expect(read(tool('w1', 'write', 'a.py'), tool('w2', 'write', 'b.py'), tool('e1', 'edit', 'c.py'))).toEqual([
      'Wrote a.py and 2 more files',
    ]);
    expect(read(tool('w1', 'write', 'a.py'), tool('e1', 'edit', 'c.py'))).toEqual(['Edited a.py and c.py']);
  });
});

describe('commands', () => {
  it('are named by the last one, without the folder it went into first', () => {
    expect(read(tool('s1', 'shell', 'cd web && npm test'))).toEqual(['Ran npm test']);
    const three = [tool('s1', 'shell', 'ls'), tool('s2', 'shell', 'git status'), tool('s3', 'shell', 'cd "my app" && npm test')];
    expect(read(three[0]!, three[2]!)).toEqual(['Ran npm test and 1 more']);
    expect(read(...three)).toEqual(['Ran npm test and 2 more commands']);
    inChinese();
    expect(read(...three)).toEqual(['运行 npm test 等 3 条命令']);
  });

  it('of several lines go by the first with something on it', () => {
    expect(read(tool('s1', 'shell', '\npython - <<EOF\nprint(1)\nEOF'))).toEqual(['Ran python - <<EOF']);
    expect(read(tool('s1', 'shell', 'pytest \\\n  -k refresh'))).toEqual(['Ran pytest']);
  });

  it('are read from what was run, for a device calls them by their first line', () => {
    const run = (id: string, command: string) => tool(id, 'shell', command.split('\n')[0]!, { input: { command } });
    const test = run('s1', 'cd web && \\\n  npm test');
    expect(read(test)).toEqual(['Ran npm test']);
    expect(read(test, run('s2', 'cd web && \\\n  npm run build'))).toEqual(['Ran npm run build and 1 more']);
  });

  it('leave out the shell Codex calls for each of them, also where the end was cut off or the quotes are gone', () => {
    const run = (command: string) => tool('s1', 'shell', command.split('\n')[0]!, { input: { command } });
    expect(read(run("/bin/zsh -lc 'cd web && npm test'"))).toEqual(['Ran npm test']);
    expect(read(run("/bin/zsh -lc 'python3 - <<EOF\nprint(1)\n…[truncated]"))).toEqual(['Ran python3 - <<EOF']);
    expect(read(tool('s1', 'shell', '/bin/bash -lc "git log --oneline'))).toEqual(['Ran git log --oneline']);
    expect(read(run('/bin/zsh -lc cd web && npm test'))).toEqual(['Ran npm test']);
  });

  it('go by what the agent says they are for, with no second verb before it', () => {
    const run = (id: string, command: string, description: string, more = {}) =>
      tool(id, 'shell', command, { input: { command, description }, ...more });
    const show = run('s1', 'gh run view 4121 --log-failed', 'Show the failed builds');
    const test = run('s2', 'cd web && npm test', 'Run the tests\nand say what failed', { status: 'failed', summary: '2 failed' });
    expect(read(test)).toEqual(['Run the tests · !2 failed']);
    expect(read(show, test)).toEqual(['Run the tests and 1 more · !1 failed']);
    expect(read(test, show, run('s3', 'make', 'Build it'))).toEqual(['Build it and 2 more commands · !1 failed']);
    inChinese();
    expect(read(show)).toEqual(['Show the failed builds']);
    expect(read(show, run('s3', 'make', '构建一遍'))).toEqual(['构建一遍 等 2 条命令']);
    expect(read(show, test)).toEqual(['Run the tests 等 2 条命令 · !1 个没成功']);
  });

  it('go by the command where the last of them came without a word on it', () => {
    const show = tool('s1', 'shell', 'git log', { input: { command: 'git log', description: 'Show the history' } });
    expect(read(show, tool('s2', 'shell', 'npm test'))).toEqual(['Ran npm test and 1 more']);
    expect(read(tool('s1', 'shell', 'npm test', { input: { command: 'npm test', description: ' ' } }))).toEqual(['Ran npm test']);
  });

  it('that were one command are one, however each was described', () => {
    const again = (id: string, description: string) => tool(id, 'shell', 'pytest', { input: { command: 'pytest', description } });
    expect(read(again('s1', 'Run the tests'), again('s2', 'Run them again'))).toEqual(['Run them again · 2 times']);
  });

  it('the agent described in the same words are that, so many times', () => {
    const run = (command: string, description?: string, more = {}) =>
      tool(command, 'shell', command, { input: { command, description }, ...more });
    const logs = ['4121', '4118', '4102'].map((id) => run(`gh run view ${id}`, 'Show the failed build logs'));
    expect(read(...logs)).toEqual(['Show the failed build logs · 3 times']);
    const cut = run('gh run view 4099', 'Show the failed build logs', { status: 'failed', summary: 'not found' });
    expect(read(...logs, cut)).toEqual(['Show the failed build logs · 4 times · !1 failed']);
    // One in other words, or without any, is a command beside them.
    expect(read(run('gh run list', 'List the builds'), ...logs)).toEqual(['Show the failed build logs and 3 more commands']);
    expect(read(run('gh auth status'), logs[0]!)).toEqual(['Show the failed build logs and 1 more']);
    inChinese();
    expect(read(run('gh run view 1', '查看失败的构建日志'), run('gh run view 2', '查看失败的构建日志'))).toEqual(['查看失败的构建日志 · 2 次']);
  });

  it('that were one command run again say how often', () => {
    expect(read(...[1, 2, 3].map((i) => tool(`s${i}`, 'shell', 'pytest')))).toEqual(['Ran pytest · 3 times']);
    inChinese();
    expect(read(...[1, 2, 3].map((i) => tool(`s${i}`, 'shell', 'pytest')))).toEqual(['运行 pytest · 3 次']);
  });
});

describe('the files under way', () => {
  const now = (kind: 'read' | 'edit', title: string, input?: Record<string, unknown>): string => {
    const thing = thingOf(kind, tool('s1', kind, title, { input }) as unknown as ToolCallEvent);
    return nowWords(kind, thing).replace('{a}', thing.name);
  };

  it('are the first of them and how many more there are', () => {
    expect(now('read', 'src/a.py')).toBe('Reading a.py');
    expect(now('read', 'src/a.py +2 more')).toBe('Reading a.py and 2 more');
    expect(now('edit', 'src/a.py +1 more')).toBe('Editing a.py and 1 more');
    inChinese();
    expect(now('read', 'src/a.py')).toBe('正在读 a.py');
    expect(now('read', 'src/a.py +2 more')).toBe('正在读 a.py 等 3 个文件');
    expect(now('edit', 'src/a.py +1 more')).toBe('正在改 a.py 等 2 个文件');
  });

  it('are one where the count is part of its name', () => {
    expect(now('read', 'docs/notes +2 more.md')).toBe('Reading notes +2 more.md');
    expect(now('read', 'docs/notes +2 more', { command: "cat 'docs/notes +2 more'" })).toBe('Reading notes +2 more');
  });
});

describe('the command under way', () => {
  const now = (description?: string): string => {
    const call = tool('s1', 'shell', 'make', { input: { command: 'make', description } }) as unknown as ToolCallEvent;
    const thing = thingOf('shell', call);
    return nowWords('shell', thing).replace('{a}', thing.name);
  };

  it('is said to be under way, but for a description, which has a verb of its own', () => {
    expect(now()).toBe('Running make');
    expect(now('Build it')).toBe('Build it');
    expect(now('构建一遍')).toBe('构建一遍');
  });

  it('is under way in Chinese also where the agent described it in Chinese', () => {
    inChinese();
    expect(now()).toBe('正在跑 make');
    expect(now('构建一遍')).toBe('正在构建一遍');
    expect(now('正则替换旧的域名')).toBe('正在正则替换旧的域名');
    // These say so themselves.
    expect(now('正在构建')).toBe('正在构建');
    expect(now('在后台启动服务')).toBe('在后台启动服务');
    // A sentence in another language is left as it is.
    expect(now('Build it')).toBe('Build it');
  });
});

describe('searches, pages, tools and sub-agents', () => {
  it('are named the same way', () => {
    expect(read(tool('q1', 'search', 'refresh_token'), tool('q2', 'search', 'FrozenClock'))).toEqual([
      'Searched for refresh_token and FrozenClock',
    ]);
    expect(read(tool('w1', 'web', 'https://docs.pytest.org/en/stable/fixture.html'))).toEqual(['Looked up docs.pytest.org']);
    expect(read(tool('t1', 'subagent', 'Audit clocks'), tool('t2', 'subagent', 'Fix them'), tool('t3', 'subagent', 'Test'))).toEqual([
      'Delegated Audit clocks and 2 more tasks',
    ]);
  });

  it('count two pages of one site as looking it up twice', () => {
    expect(read(tool('w1', 'web', 'https://a.dev/x'), tool('w2', 'web', 'https://a.dev/y'))).toEqual(['Looked up a.dev · 2 times']);
  });

  it('go by the tool where one was used on different things, and leave out its server', () => {
    const issue = (id: string, title: string) => ({ ...tool(id, 'mcp', title), tool: 'mcp__github__get_issue' });
    expect(read(issue('m1', 'issue 12'))).toEqual(['Used issue 12']);
    inChinese();
    expect(read(issue('m1', 'issue 12'), issue('m2', 'issue 13'), issue('m3', 'issue 14'))).toEqual(['用了 get_issue · 3 次']);
    const click = { ...tool('m4', 'mcp', ''), tool: 'playwright.browser_click' };
    expect(read(issue('m1', 'issue 12'), issue('m2', 'issue 13'), click)).toEqual(['用了 get_issue 和 browser_click']);
  });

  it('do not go by a description, which another tool may be given as any other argument', () => {
    const issue = { ...tool('m1', 'mcp', 'create_issue', { input: { description: 'The login fails' } }), tool: 'mcp__github__create_issue' };
    expect(read(issue)).toEqual(['Used create_issue']);
  });

  it('say how many steps a sub-agent took, those of its own included, and not what was asked twice', () => {
    const inside = (id: string, parent: string, kind = 'read') => ({ ...tool(id, kind, id), parent_block_id: parent });
    const words = read(
      tool('t', 'subagent', 'Audit clocks', { summary: 'Audit clocks' }),
      inside('a', 't'),
      inside('b', 't', 'subagent'),
      inside('c', 'b'),
      { kind: 'assistant_text', block_id: 'd', parent_block_id: 't', text: 'All good', done: true },
    );
    expect(words).toEqual(['Delegated Audit clocks · 3 steps']);
    const one = [tool('t', 'subagent', 'Audit clocks', { summary: 'Audit clocks' }), inside('a', 't')] as const;
    expect(read(...one)).toEqual(['Delegated Audit clocks · 1 step']);
    inChinese();
    expect(read(...one)).toEqual(['派子 Agent 做了 Audit clocks · 1 步']);
  });

  it('say of a to-do list only that it was updated', () => {
    expect(read(tool('l1', 'todo', '3 items'), tool('l2', 'todo', '4 items'))).toEqual(['Updated its to-dos']);
  });
});

describe('how it went', () => {
  const failed = (id: string, more = {}) => tool(id, 'shell', 'pytest -k refresh', { status: 'failed', ...more });

  it('is said of a lone failure in the device’s words, or in ours', () => {
    expect(read(failed('s1', { summary: '2 failed' }))).toEqual(['Ran pytest -k refresh · !2 failed']);
    expect(read(failed('s1'))).toEqual(['Ran pytest -k refresh · !failed']);
    inChinese();
    expect(read(failed('s1'))).toEqual(['运行 pytest -k refresh · !没成功']);
  });

  it('is counted over several, wherever among them they failed', () => {
    expect(read(failed('s1'), failed('s2'), tool('s3', 'shell', 'ls'))).toEqual(['Ran ls and 2 more commands · !2 failed']);
  });

  it('is a stop when the last of them was cut short', () => {
    const cancelled = tool('s2', 'shell', 'sleep 99', { status: 'cancelled' });
    expect(read(cancelled)).toEqual(['Ran sleep 99 · cancelled']);
    expect(read(tool('s1', 'shell', 'ls'), cancelled)).toEqual(['Ran sleep 99 and 1 more · cancelled']);
    expect(read(cancelled, tool('s1', 'shell', 'ls'))).toEqual(['Ran ls and 1 more']);
  });

  it('is a lone success’s own summary, unless that says nothing', () => {
    expect(read(tool('s1', 'shell', 'pytest --count 100', { summary: '100 passed' }))).toEqual(['Ran pytest --count 100 · 100 passed']);
    expect(read(tool('s1', 'shell', 'ls', { summary: 'exit 0' }))).toEqual(['Ran ls']);
    const diff = { path: 'a.py', additions: 1, deletions: 0 };
    expect(read(tool('e1', 'edit', 'a.py', { summary: '1 file', diff }))).toEqual(['Edited a.py · +1 −0']);
  });

  it('is cut to what the end of a line can hold', () => {
    const [words = ''] = read(failed('s1', { summary: `${'a long story '.repeat(12)}\nand more` }));
    expect(words.length).toBeLessThan(100);
    expect(words.endsWith('…')).toBe(true);
  });
});

describe('thinking', () => {
  it('says how long it took and in how many parts', () => {
    expect(read(thought('t1', { duration_ms: 12_400 }))).toEqual(['Thought for 12s']);
    inChinese();
    expect(read(thought('t1', { duration_ms: 4000 }), thought('t2', { duration_ms: 8000 }))).toEqual(['想了 12 秒 · 2 段']);
    expect(read(thought('t1', { duration_ms: 72_000 }))).toEqual(['想了 1 分 12 秒']);
  });

  it('makes no time up: one part without it leaves all of it unsaid', () => {
    expect(read(thought('t1', { duration_ms: 4000 }), thought('t2'))).toEqual(['Thought for a moment · 2 parts']);
    expect(read(thought('t1', { duration_ms: 300 }))).toEqual(['Thought for a moment']);
  });

  it('is timed by this app where it watched from the beginning', () => {
    const part = (seq: number, done: boolean): SessionEvent =>
      ({ seq, first_seq: 5, ts: seq * 1000, kind: 'thinking', block_id: 'th', delta: 'x', done }) as SessionEvent;
    const watched = [5, 6, 14].reduce((state, seq) => applyEvent(state, part(seq, seq === 14)), emptyTimeline());
    const { rows } = rowBuilder()({ timeline: watched, detail: 'simple', turnSince: null, kept: NONE });
    const row = rows[0] as StepsRow;
    expect(sentence(stepWords(row.group, row.steps))).toBe('Thought for 9s');
    // One read from history says when it ended and no more.
    expect(read(asked('u1'), thought('th'))).toEqual(['Thought for a moment']);
  });
});
