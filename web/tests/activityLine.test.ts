/** The second line of a session's row, from its summary alone (A73). */
import { afterEach, describe, expect, it } from 'vitest';
import { timeText } from '../src/features/chat/resume';
import { activityLine } from '../src/features/sessions/activityLine';
import { useSettings } from '../src/stores/settings';
import type { Session, SessionActivity } from '../src/protocol/types';
import { sessions } from '../mock/fixtures';

const NOW = new Date(2026, 11, 23, 14, 0).getTime();
const LATER = new Date(2026, 11, 23, 15, 50).getTime();
const MINUTE = 60_000;

const sample = sessions[0];
if (!sample) throw new Error('the mock has no session');

/** A session with nothing to say about itself but what a test gives it. */
const session = (fields: Partial<Session>): Session => ({
  ...sample,
  cwd: '/Users/me/dev/orbit/gateway',
  state: 'idle',
  state_detail: null,
  control: 'remote',
  turn: null,
  resume: null,
  activity: null,
  ...fields,
});

const activity = (kind: SessionActivity['kind'], more: Partial<SessionActivity> = {}): SessionActivity => ({
  kind,
  at: NOW - MINUTE,
  ...more,
});

const line = (fields: Partial<Session>, online = true) => activityLine(session(fields), online, NOW);

const inChinese = () => useSettings.setState({ language: 'zh-Hans' });

afterEach(() => useSettings.setState({ language: 'en' }));

describe("a session's second line", () => {
  it('leads with what waits for the person, and then what for', () => {
    const ask = activity('ask', { text: 'reinstall the dependencies', tool_kind: 'shell' });
    expect(line({ state: 'needs_approval', activity: ask })).toEqual({
      lead: { tone: 'waiting', text: 'Needs your OK' },
      text: 'reinstall the dependencies',
    });
    expect(line({ state: 'needs_input', activity: ask }).lead).toEqual({
      tone: 'waiting',
      text: 'Needs your answer',
    });
    inChinese();
    expect(line({ state: 'needs_approval' })).toEqual({
      lead: { tone: 'waiting', text: '等你批准' },
      text: '',
    });
  });

  it('leads with a failure, and then why', () => {
    const failed = activity('failed', { text: 'the build broke' });
    const expected = { lead: { tone: 'failed', text: "Didn't finish" }, text: 'the build broke' };
    expect(line({ state: 'error', activity: failed })).toEqual(expected);
    expect(line({ state: 'idle', activity: failed })).toEqual(expected);
    expect(line({ state: 'readonly', control: 'terminal', activity: failed })).toEqual(expected);
    expect(line({ state: 'error', state_detail: 'exit code 1' }).text).toBe('exit code 1');
    expect(line({ state: 'error' }).text).toBe('');
  });

  it('names the step an agent is on', () => {
    const step = activity('step', { tool_kind: 'shell', text: 'pytest' });
    expect(line({ state: 'running', activity: step })).toEqual({ lead: null, text: 'Running pytest' });
    expect(line({ state: 'running', activity: activity('think') }).text).toBe('Thinking');
    expect(line({ state: 'running', activity: activity('write') }).text).toBe('Writing its reply');
    expect(line({ state: 'running', activity: activity('step', { tool_kind: 'todo' }) }).text).toBe(
      'Updating its to-dos',
    );
    inChinese();
    expect(line({ state: 'running', activity: step }).text).toBe('正在跑 pytest');
    expect(line({ state: 'starting' }).text).toBe('正在启动');
  });

  it('counts the files of a step, and of a request, after the first', () => {
    const files = { tool_kind: 'edit', text: 'a.py +2 more' } as const;
    const step = (more: Partial<SessionActivity>) => line({ state: 'running', activity: activity('step', more) }).text;
    const asked = () => line({ state: 'needs_approval', activity: activity('ask', files) }).text;
    expect(step({ ...files, tool_kind: 'read' })).toBe('Reading a.py and 2 more');
    expect(asked()).toBe('a.py and 2 more');
    // Part of a name, and what a search was for.
    expect(step({ tool_kind: 'read', text: 'notes +2 more.md' })).toBe('Reading notes +2 more.md');
    expect(step({ tool_kind: 'search', text: 'a +2 more' })).toBe('Searching for a +2 more');
    inChinese();
    expect(step({ ...files, tool_kind: 'read' })).toBe('正在读 a.py 等 3 个文件');
    expect(step(files)).toBe('正在改 a.py 等 3 个文件');
    expect(asked()).toBe('a.py 等 3 个文件');
  });

  it("lets the agent's own words for a command stand alone", () => {
    const said = (text: string) =>
      line({ state: 'running', activity: activity('step', { tool_kind: 'shell', text, described: true }) });
    expect(said('Run the auth tests')).toEqual({ lead: null, text: 'Run the auth tests' });
    expect(said('跑完整的认证测试').text).toBe('跑完整的认证测试');
    inChinese();
    expect(said('Run the auth tests').text).toBe('Run the auth tests');
    // The same words as at the end of the conversation, which say that it is still at it.
    expect(said('跑完整的认证测试').text).toBe('正在跑完整的认证测试');
  });

  it('says how long the turn has run where nothing says what it is doing', () => {
    const turn = (ago: number) => ({ turn_id: 't', started_at: NOW - ago });
    expect(line({ state: 'running', turn: turn(4 * MINUTE) }).text).toBe('Working · 4m');
    expect(line({ state: 'running', turn: turn(135 * MINUTE) }).text).toBe('Working · 2h');
    expect(line({ state: 'running', turn: turn(20_000) }).text).toBe('Working');
    // A device whose clock runs ahead, a turn nobody dated, and a step nobody named.
    expect(line({ state: 'running', turn: turn(-MINUTE) }).text).toBe('Working');
    expect(line({ state: 'running' }).text).toBe('Working');
    expect(
      line({ state: 'running', activity: activity('step', { tool_kind: 'read' }), turn: turn(4 * MINUTE) }).text,
    ).toBe('Working · 4m');
    // What the last turn left says nothing about this one.
    expect(line({ state: 'running', activity: activity('reply', { text: 'Done.' }) }).text).toBe('Working');
    inChinese();
    expect(line({ state: 'running', turn: turn(4 * MINUTE) }).text).toBe('正在干活 · 4 分钟');
  });

  it('puts a pending resume before everything the session reports', () => {
    const resume = { at: LATER, estimated: false, attempts: 0 };
    expect(line({ state: 'idle', resume, activity: activity('limit') }).text).toBe(
      `Out of quota, back at ${timeText(LATER, NOW)}`,
    );
    inChinese();
    expect(line({ state: 'needs_approval', resume })).toEqual({ lead: null, text: '额度用完，15:50 继续' });
  });

  it('does not call a time certain that the device worked out itself', () => {
    const resume = { at: LATER, estimated: true, attempts: 1 };
    expect(line({ state: 'idle', resume }).text).toBe(`Out of quota, back about ${timeText(LATER, NOW)}`);
    inChinese();
    expect(line({ state: 'idle', resume }).text).toBe('额度用完，约于 15:50 继续');
  });

  it('says when a used-up quota is back, if the vendor said', () => {
    expect(line({ activity: activity('limit', { resets_at: LATER }) }).text).toBe(
      `Out of quota until ${timeText(LATER, NOW)}`,
    );
    expect(line({ activity: activity('limit', { resets_at: null }) }).text).toBe('Out of quota');
    expect(line({ state: 'error', activity: activity('limit') })).toEqual({
      lead: { tone: 'failed', text: "Didn't finish" },
      text: 'Out of quota',
    });
    inChinese();
    expect(line({ activity: activity('limit', { resets_at: LATER }) }).text).toBe('额度用完，15:50 恢复');
  });

  it('is the last thing the agent said once it is at rest', () => {
    const reply = activity('reply', { text: 'All the types check.' });
    expect(line({ activity: reply })).toEqual({ lead: null, text: 'All the types check.' });
    expect(line({ state: 'readonly', control: 'terminal', activity: reply }).text).toBe('All the types check.');
    expect(line({ state: 'stopped', activity: reply }).text).toBe('All the types check.');
  });

  it('falls back to the terminal that holds it, and then to its folder', () => {
    expect(line({ state: 'readonly', control: 'terminal' }).text).toBe('Open in its terminal');
    expect(line({}).text).toBe('~/dev/orbit/gateway');
    expect(line({ state: 'stopped' }).text).toBe('~/dev/orbit/gateway');
    // An older gateway sends no activity at all, and one that has nothing to say sends no text.
    expect(line({ activity: undefined }).text).toBe('~/dev/orbit/gateway');
    expect(line({ activity: activity('reply') }).text).toBe('~/dev/orbit/gateway');
  });

  it('shows only the last words of a session on an offline device', () => {
    const step = activity('step', { tool_kind: 'shell', text: 'pytest' });
    expect(line({ state: 'running', activity: step }, false).text).toBe('~/dev/orbit/gateway');
    expect(line({ state: 'needs_approval', activity: activity('ask', { text: 'x' }) }, false)).toEqual({
      lead: null,
      text: '~/dev/orbit/gateway',
    });
    expect(line({ activity: activity('failed', { text: 'x' }) }, false).lead).toBeNull();
    expect(line({ resume: { at: LATER, estimated: true, attempts: 1 } }, false).text).toBe('~/dev/orbit/gateway');
    expect(line({ activity: activity('reply', { text: 'Done.' }) }, false).text).toBe('Done.');
  });
});

describe('sub-agents at work (A76)', () => {
  const subagents = (working: number) => ({ working, items: [] });
  const step = activity('step', { text: 'pytest', tool_kind: 'shell' });

  it('come before what the session itself is at', () => {
    const alone = line({ state: 'running', activity: step }).text;
    expect(line({ state: 'running', activity: step, subagents: subagents(2) }).text).toBe(`2 sub-agents · ${alone}`);
  });

  it('are what is going on once the session has handed the work over', () => {
    const said = activity('reply', { text: 'Two agents are on it.' });
    expect(line({ state: 'running', activity: said, subagents: subagents(1) }).text).toBe('1 sub-agent working');
    inChinese();
    expect(line({ state: 'running', activity: said, subagents: subagents(3) }).text).toBe('3 个子 Agent 在工作');
  });

  it('are not mentioned by a session at rest, nor where the computer is offline', () => {
    expect(line({ state: 'idle', subagents: subagents(2) }).text).not.toContain('sub-agent');
    expect(line({ state: 'running', subagents: subagents(2) }, false).text).not.toContain('sub-agent');
  });
});
