/**
 * What the reader opened stays open: while steps join its row, when an older
 * page changes what the row begins with, and through a change of the level of
 * detail. `docs/DESIGN.md` § "The timeline".
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Timeline } from '../src/features/chat/Timeline';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { applyEvents, mergeHistory, type TimelineState } from '../src/stores/timeline';
import { strings } from '../src/strings';
import type { Device, Session, SessionEvent } from '../src/protocol/types';
import { linesEndInside } from './lineEnds';
import { threeFiles, threeFilesTitle } from './threeFiles';
import { asked, said, thought, timelineOf, tool } from './timelineItems';

const scrollTo = HTMLElement.prototype.scrollTo;

beforeEach(() => {
  HTMLElement.prototype.scrollTo = () => undefined;
  useSettings.setState({ timelineDetail: 'simple', language: 'en' });
});

afterEach(() => {
  cleanup();
  HTMLElement.prototype.scrollTo = scrollTo;
  useSessions.setState({ sessions: {} });
  useDevices.setState({ devices: [] });
  useSettings.setState({ timelineDetail: 'simple' });
  vi.restoreAllMocks();
});

function setup(initial: TimelineState) {
  const onOpenFull = vi.fn(() => Promise.resolve());
  const element = (timeline: TimelineState) => (
    <Timeline
      sessionKey="dev/ses"
      current
      pagesAsked={1}
      timeline={timeline}
      historyLoading={false}
      historyHasMore
      historyLoaded
      repairing={false}
      error={null}
      onRetry={vi.fn()}
      onOpenFull={onOpenFull}
      onApprove={vi.fn().mockResolvedValue(undefined)}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onLoadOlder={vi.fn()}
    />
  );
  const view = render(element(initial));
  return { onOpenFull, update: (next: TimelineState) => view.rerender(element(next)) };
}

/** What an open step says of itself over everything else, part by part: a line may end after any of them. */
const about = () => [...document.querySelectorAll('.step-about.facts > span')].map((part) => part.textContent);

/** The lines of steps on screen, those inside others indented, an open one marked. */
function lines(): string[] {
  return [...document.querySelectorAll('.hint-row')].map((row) => {
    const depth = document.querySelectorAll('.step-list, .step-chain').length === 0 ? 0 : depthOf(row);
    const open = row.getAttribute('aria-expanded') === 'true' ? ' v' : '';
    return `${'  '.repeat(depth)}${row.querySelector('.hint-words')?.textContent ?? ''}${open}`;
  });
}

function depthOf(row: Element): number {
  let depth = 0;
  for (let at = row.closest('.step-list, .step-chain'); at; at = at.parentElement?.closest('.step-list, .step-chain') ?? null) depth += 1;
  return depth;
}

const press = async (name: RegExp | string): Promise<void> => {
  await userEvent.click(screen.getByRole('button', { name }));
};

const later = (seq: number, event: Record<string, unknown>): SessionEvent =>
  ({ seq, ts: seq * 1000, ...event }) as unknown as SessionEvent;

const reads = [
  tool('r1', 'read', 'a.py', { output: 'first file' }),
  tool('r2', 'read', 'b.py', { output: 'second file' }),
];

describe('a row of several steps', () => {
  it('opens to a line for each, and each of those to its details', async () => {
    setup(timelineOf(asked('u1'), ...reads));
    expect(lines()).toEqual(['Read a.py and b.py']);

    await press(/a\.py and b\.py/);
    expect(lines()).toEqual(['Read a.py and b.py v', '  Read a.py', '  Read b.py']);
    expect(screen.queryByText('second file')).toBeNull();

    await press('Read b.py');
    expect(lines()).toEqual(['Read a.py and b.py v', '  Read a.py', '  Read b.py v']);
    expect(screen.getByText('second file')).toBeInTheDocument();

    // Closed, it is one line, and opened again it is as it was at first.
    await press(/a\.py and b\.py/);
    expect(lines()).toEqual(['Read a.py and b.py']);
    await press(/a\.py and b\.py/);
    expect(lines()).toEqual(['Read a.py and b.py v', '  Read a.py', '  Read b.py']);
  });

  it('of one step opens to its details at once', async () => {
    setup(timelineOf(reads[0]!));
    await press('Read a.py');
    expect(lines()).toEqual(['Read a.py v']);
    expect(screen.getByText('first file')).toBeInTheDocument();
  });
});

describe('commands the agent described', () => {
  it('go by that, one and several alike, with the command a hover or a press away', async () => {
    const run = (id: string, command: string, description: string) => tool(id, 'shell', command, { input: { command, description } });
    const test = 'cd web && npx vitest run tests/auth';
    setup(timelineOf(run('s1', 'gh run view 4121', 'Show the failed build'), run('s2', test, 'Run the auth tests')));
    expect(lines()).toEqual(['Run the auth tests and 1 more']);
    expect(screen.getByText('Run the auth tests')).toHaveAttribute('title', test);

    await press(/Run the auth tests/);
    expect(lines()).toEqual(['Run the auth tests and 1 more v', '  Show the failed build', '  Run the auth tests']);
    await press('Run the auth tests');
    expect(screen.getByText(test, { selector: 'pre' })).toBeInTheDocument();
  });
});

describe('a command longer than its line', () => {
  it('has its options in one piece once it is open', async () => {
    const command = 'uv run pytest tests/auth --junitxml "out/junit-1.xml"';
    linesEndInside('--junitxml');
    setup(timelineOf(tool('s1', 'shell', command, { input: { command, description: 'Run the auth tests' } })));
    await press('Run the auth tests');
    const text = document.querySelector('.output-box > pre');
    expect(text?.textContent).toBe(command);
    expect([...text!.children].map((word) => word.textContent)).toEqual(['--junitxml', '"out/junit-1.xml"']);
  });
});

describe('a reading that was a command', () => {
  it('is said as a reading, and shows the command once it is open', async () => {
    const command = 'cat a.py b.py c.py';
    const input = { command: `/bin/zsh -lc '${command}'`, cwd: '/dev/web' };
    setup(timelineOf(tool('r1', 'read', 'a.py +2 more', { input, summary: 'exit 0' })));
    expect(lines()).toEqual(['Read a.py and 2 more files']);

    await press(/Read a\.py/);
    expect(screen.getByText(command, { selector: 'pre' })).toBeInTheDocument();
    expect(screen.queryByText(strings.chat.input)).toBeNull();
    // It printed nothing, as a command may.
    expect(screen.getByText('No output')).toBeInTheDocument();
    expect(about()).toEqual(['Read', 'a.py and 2 more', '/dev/web', 'exit 0']);
  });
});

describe('a change to several files', () => {
  it('says once how many, in the words of the interface', async () => {
    const diff = { path: 'src/a.py', additions: 9, deletions: 4, patch: '@@ -1 +1 @@\n-a\n+b\n' };
    const patch = tool('p1', 'edit', 'src/a.py +2 more', { tool: 'Apply patch', diff, summary: '3 files', duration_ms: 1200 });
    setup(timelineOf(patch));
    await press(/Edited a\.py/);
    expect(about()).toEqual(['Apply patch', 'src/a.py and 2 more', '1.2s']);
  });

  it('has a card for each, and says under the last when the device cut it', async () => {
    const step = (diff: typeof threeFiles & { patch_truncated?: boolean }) =>
      timelineOf(tool('p1', 'edit', threeFilesTitle, { tool: 'Apply patch', diff }));
    const { update } = setup(step(threeFiles));
    await press(/Edited package\.json/);
    const names = () => [...document.querySelectorAll('.step-details .file-name')].map((name) => name.textContent);
    expect(names()).toEqual(['package.json', 'clock.ts', 'seed.sql']);
    expect(screen.queryByText(strings.approvals.cut)).toBeNull();

    const cut = threeFiles.patch.slice(0, threeFiles.patch.indexOf('+export const later'));
    update(step({ ...threeFiles, patch: `${cut}\n…[truncated]`, patch_truncated: true }));
    expect(names()).toEqual(['package.json', 'clock.ts']);
    expect(screen.getByText(strings.approvals.cut)).toBeInTheDocument();
  });

  it('keeps open the one that was opened, whatever becomes of its row', async () => {
    const long = (name: string) =>
      `--- /dev/null\n+++ b/${name}\n@@ -0,0 +1,20 @@\n${Array.from({ length: 20 }, (_, i) => `+${name} ${i + 1}\n`).join('')}`;
    const diff = { path: 'a.py', additions: 40, deletions: 0, patch: long('a.py') + long('b.py') };
    const one = timelineOf(tool('p1', 'edit', 'a.py +1 more', { tool: 'Apply patch', diff }));
    const { update } = setup(one);
    await press(/Edited a\.py/);
    await userEvent.click(screen.getAllByRole('button', { name: strings.steps.openAll })[1]!);
    expect(screen.getByText('b.py 20')).toBeInTheDocument();
    expect(screen.queryByText('a.py 20')).toBeNull();

    update(applyEvents(one, [later(2, tool('p2', 'edit', 'c.py'))]));
    expect(screen.getByText('b.py 20')).toBeInTheDocument();
    expect(screen.queryByText('a.py 20')).toBeNull();
  });
});

describe('what is open', () => {
  it('stays open while steps join its row', async () => {
    const one = timelineOf(reads[0]!);
    const { update } = setup(one);
    await press('Read a.py');

    const two = applyEvents(one, [later(2, reads[1]!)]);
    update(two);
    expect(lines()).toEqual(['Read a.py and b.py v', '  Read a.py v', '  Read b.py']);
    expect(screen.getByText('first file')).toBeInTheDocument();

    update(applyEvents(two, [later(3, tool('r3', 'read', 'c.py'))]));
    expect(lines()).toEqual(['Read a.py and 2 more files v', '  Read a.py v', '  Read b.py', '  Read c.py']);
  });

  it('stays open when an older page brings the steps its row begins with', async () => {
    const newest = applyEvents(timelineOf(), [later(11, reads[0]!), later(12, reads[1]!)]);
    const { update } = setup(newest);
    await press(/a\.py and b\.py/);
    await press('Read b.py');

    update(mergeHistory(newest, [later(9, asked('u1')), later(10, tool('r0', 'read', 'z.py'))]));
    expect(lines()).toEqual(['Read z.py and 2 more files v', '  Read z.py', '  Read a.py', '  Read b.py v']);
    expect(screen.getByText('second file')).toBeInTheDocument();
  });

  it('stays open through a change of the level of detail', async () => {
    setup(timelineOf(...reads));
    await press(/a\.py and b\.py/);
    await press('Read b.py');

    act(() => useSettings.setState({ timelineDetail: 'detailed' }));
    expect(lines()).toEqual(['Read a.py', 'Read b.py v']);
    act(() => useSettings.setState({ timelineDetail: 'simple' }));
    expect(lines()).toEqual(['Read a.py and b.py v', '  Read a.py', '  Read b.py v']);
  });

  it('keeps a long output at its full length', async () => {
    const output = Array.from({ length: 30 }, (_, i) => `line ${i + 1}`).join('\n');
    const one = timelineOf(tool('r1', 'read', 'a.py', { output }));
    const { update } = setup(one);
    await press('Read a.py');
    expect(screen.queryByText(/line 30/)).toBeNull();
    await press(/30/);
    expect(screen.getByText(/line 30/)).toBeInTheDocument();

    update(applyEvents(one, [later(2, reads[1]!)]));
    expect(screen.getByText(/line 30/)).toBeInTheDocument();
  });
});

describe('the step under way', () => {
  beforeEach(() => {
    useDevices.setState({ devices: [{ device_id: 'dev', online: true } as Device] });
    useSessions.setState({
      sessions: { 'dev/ses': { device_id: 'dev', session_id: 'ses', state: 'running', turn: { turn_id: 't', started_at: 1500 } } as Session },
    });
  });

  const running = { status: 'running' as const, started_at: 2000, output: 'collected 20 items' };

  it('is the line at the end alone, until it is done', () => {
    const timeline = timelineOf(asked('u1'), tool('s1', 'shell', 'pytest', running));
    const { update } = setup(timeline);
    expect(lines()).toEqual([]);

    update(applyEvents(timeline, [later(3, tool('s1', 'shell', 'pytest', { summary: '20 passed' }))]));
    expect(lines()).toEqual(['Ran pytest · 20 passed']);
  });

  it('keeps the row it has once the reader opened it', async () => {
    useSettings.setState({ timelineDetail: 'detailed' });
    setup(timelineOf(asked('u1'), tool('s1', 'shell', 'pytest', running)));
    // What it printed so far shows without opening it.
    expect(screen.getByText('collected 20 items')).toBeInTheDocument();

    await press(/pytest/);
    act(() => useSettings.setState({ timelineDetail: 'simple' }));
    expect(lines()).toEqual([expect.stringMatching(/^Running pytest( · .+)? v$/)]);

    // Closed again, it is still where the reader found it.
    await press(/pytest/);
    expect(lines()).toHaveLength(1);
  });
});

describe('a sub-agent', () => {
  const task = [
    tool('task', 'subagent', 'Audit clocks', { input: { prompt: 'Look at every clock.' } }),
    { ...thought('in0'), parent_block_id: 'task' },
    { ...tool('in1', 'read', 'clock.py', { output: 'the clock' }), parent_block_id: 'task' },
    { ...said('in2', 'All clocks are fine.'), parent_block_id: 'task' },
  ];

  it('is one line that says how many steps it took, with all of them behind it', async () => {
    setup(timelineOf(...task));
    expect(lines()).toEqual(['Delegated Audit clocks · 2 steps']);

    await press(/Audit clocks/);
    expect(lines()).toEqual(['Delegated Audit clocks · 2 steps v', '  Thought for a moment', '  Read clock.py']);
    expect(screen.getByText('Look at every clock.')).toBeInTheDocument();
    expect(await screen.findByText('All clocks are fine.')).toBeInTheDocument();

    await press('Read clock.py');
    expect(screen.getByText('the clock')).toBeInTheDocument();
  });

  it('has them under it from the start at Detailed', () => {
    useSettings.setState({ timelineDetail: 'detailed' });
    setup(timelineOf(...task));
    expect(lines()).toEqual(['Delegated Audit clocks · 2 steps', '  Thought for a moment', '  Read clock.py']);
  });
});

describe('a long run of steps', () => {
  const run = (count: number) =>
    Array.from({ length: count }, (_, i) => tool(`s${i + 1}`, i % 2 ? 'read' : 'shell', `x${i + 1}`));

  it('has its beginning behind a line, which brings it back and puts it away', async () => {
    setup(timelineOf(asked('u1'), ...run(9)));
    expect(lines()).toEqual(['4 earlier steps', 'Ran x5', 'Read x6', 'Ran x7', 'Read x8', 'Ran x9']);

    await press('4 earlier steps');
    expect(lines()).toHaveLength(10);
    expect(lines()[0]).toBe('4 earlier steps v');

    await press('4 earlier steps');
    expect(lines()).toHaveLength(6);
  });

  it('is whole at Detailed', () => {
    useSettings.setState({ timelineDetail: 'detailed' });
    setup(timelineOf(asked('u1'), ...run(9)));
    expect(lines()).toHaveLength(9);
  });
});

describe('what a command answered (A27)', () => {
  it('has a row of its own, which opens to all of it', async () => {
    const usage = { ...tool('c1', 'other', '/usage', { output: 'Session 12% used', summary: '12% used' }), tool: '/usage' };
    setup(timelineOf(usage));
    expect(lines()).toEqual(['/usage · 12% used']);
    await press(/usage/);
    expect(screen.getByText('Session 12% used')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: strings.chat.openFullOutput })).toBeNull();
  });
});
