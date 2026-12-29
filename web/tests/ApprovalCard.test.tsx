import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent, devices } from '../mock/fixtures';
import { ApprovalCard } from '../src/features/chat/blocks/ApprovalCard';
import { createOpened, OpenedContext } from '../src/features/chat/openedSteps';
import type { ApprovalEvent, Session } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';
import { fixturesAvailable, readFixture } from './fixtures';
import { linesEndInside } from './lineEnds';
import { threeFiles, threeFilesTitle } from './threeFiles';

const device = { ...devices[0]!, agents: [claudeAgent] };
const KEY = `${device.device_id}/ses-1`;

const COMMAND = 'git commit -am "fix: isolate the auth clock"';

const pending: ApprovalEvent = {
  seq: 12,
  ts: 1_700_000_000_000,
  kind: 'approval',
  block_id: 'ap-1',
  request_id: 'req-1',
  tool: 'Bash',
  tool_kind: 'shell',
  title: COMMAND,
  input: { command: COMMAND },
  status: 'pending',
  options: [
    { id: 'allow', label: 'Allow once', style: 'primary' },
    { id: 'allow_session', label: 'Allow for this session', style: 'secondary' },
    { id: 'deny', label: 'Deny', style: 'danger' },
  ],
};

const access: ApprovalEvent = {
  ...pending,
  tool: 'Permissions',
  tool_kind: 'other',
  title: 'Install the browser the tests need',
  input: {
    reason: 'Install the browser the tests need',
    permissions: { network: { enabled: true }, fileSystem: { read: null, write: ['/Users/me/Library/Caches'] } },
  },
};

const edit: ApprovalEvent = {
  ...pending,
  tool: 'Edit',
  tool_kind: 'edit',
  title: 'a.py',
  input: { file_path: '/w/a.py', old_string: 'x', new_string: 'y', replace_all: true, grantRoot: '/Users/me/dev' },
};

/** The files of the change on the card, what becomes of each, and how much of it changes. */
const changed = () =>
  [...document.querySelectorAll('.ask-change .code-card-head')].map((head) =>
    ['.file-name', '.code-card-fate', '.code-card-aside'].flatMap((part) => head.querySelector(part)?.textContent ?? []).join(' '),
  );
/** What stands under the title: the thing in full, or how much it is. */
const inFull = () => document.querySelector('.ask-object')?.textContent;
/** What the tool was given that the card has no words for, each under its name. */
const laidOut = () =>
  [...document.querySelectorAll('.ask-fields > li')].map((field) =>
    ['.ask-name', '.ask-text'].map((part) => field.querySelector(part)?.textContent?.replace(/\n$/, '')).join(' '),
  );
const details = () => screen.queryByRole('button', { name: 'Details' });
/** The access asked for, one by one. */
const grants = () => [...document.querySelectorAll('.ask-grants > li')].map((grant) => grant.textContent);
/** What makes a command or a change more than it looks, one by one. */
const notes = () => [...document.querySelectorAll('.ask-note .facts > span')].map((note) => note.textContent);
/** The paths in a part of the card, name by name: each is a box of its own, which a line takes whole. */
const names = (part: string) => [...document.querySelectorAll(`${part} .path-part`)].map((name) => name.textContent);

const settled = (decision: ApprovalEvent['decision'], event = pending): ApprovalEvent => ({
  ...event,
  status: 'resolved',
  decision,
});

type Decide = (requestId: string, optionId: string, message?: string) => Promise<void>;

const element = (event: ApprovalEvent, onDecide: Decide = vi.fn()) => (
  <ApprovalCard event={event} sessionKey={KEY} onDecide={onDecide} />
);
const draw = (event: ApprovalEvent, onDecide?: Decide) => render(element(event, onDecide));

/** The card, by the words that name it. */
const card = (name: string | RegExp) => screen.getByRole('group', { name });
/** The computer and the folder, each a fact of its own: the dot between them is the stylesheet's. */
const place = () =>
  [...document.querySelectorAll('.ask-place .facts > span')].map((part) => part.textContent);
const optionNames = () =>
  [...document.querySelectorAll('.approval-actions button')].map((b) => b.textContent);
/** The line a settled request leaves: what it says, and the button it is. */
const line = () => screen.getByRole('button', { expanded: false });

beforeEach(() => {
  useDevices.setState({ devices: [device], loaded: true, error: null, updateErrors: {} });
  useSessions.setState({
    sessions: {
      [KEY]: {
        session_id: 'ses-1',
        device_id: device.device_id,
        agent: 'claude',
        cwd: '/Users/me/dev/gateway',
      } as Session,
    },
  });
});

afterEach(() => {
  useSettings.setState({ language: 'en' });
});

describe('what an approval says it is for', () => {
  it('shows a command whole, on the computer and in the folder it would run in', () => {
    draw(pending);
    expect(card('Claude Code wants to run this command')).toBeInTheDocument();
    expect(screen.getByText(COMMAND)).toBeInTheDocument();
    expect(place()).toEqual([device.name, '~/dev/gateway']);
  });

  it('draws what the folder hides, and keeps each of its names in one piece', () => {
    const at = useSessions.getState().sessions[KEY]!;
    useSessions.setState({ sessions: { [KEY]: { ...at, cwd: '/srv/pay\u200bments/how-to' } } });
    draw(pending);
    expect(place()).toEqual([device.name, '/srv/payU+200Bments/how-to']);
    expect(document.querySelector('.ask-place .ask-unseen')).toHaveTextContent(/^U\+200B$/);
    expect(names('.ask-place')).toEqual(['/', 'srv/', 'payU+200Bments/', 'how-to']);
  });

  it.each([
    ['', { reason: 'Commit the fix before the next step' }],
    [' to a device from before A73', { input: { command: COMMAND, description: 'Commit the fix before the next step' } }],
  ])("leads with the agent's own reason where it gave one%s", (_, given) => {
    draw({ ...pending, ...given });
    expect(card('Claude Code wants to run Commit the fix before the next step')).toBeInTheDocument();
    expect(screen.getByText('Claude Code wants to run')).toBeInTheDocument();
    expect(screen.getByText(COMMAND)).toBeInTheDocument();
  });

  it('draws what a command hides, and copies it as it is', async () => {
    const user = userEvent.setup();
    const command = 'echo safe\u202e # \rrm -rf ~';
    draw({ ...pending, title: command, input: { command } });
    expect(screen.getByText('U+202E')).toBeInTheDocument();
    expect(screen.getByText('U+000D')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Copy' }));
    expect(await navigator.clipboard.readText()).toBe(command);
    expect(screen.getByRole('button', { name: 'Copied' })).toBeInTheDocument();
  });

  it('names the file of a change and draws the change itself', () => {
    draw({
      ...pending,
      tool: 'Edit',
      tool_kind: 'edit',
      title: 'auth/tokens.py',
      input: { file_path: '/Users/me/dev/gateway/auth/tokens.py', old_string: 'a = 1', new_string: 'a = 2' },
    });
    expect(card(/^Claude Code wants to edit tokens\.py$/)).toBeInTheDocument();
    expect(inFull()).toBe('~/dev/gateway/auth/tokens.py');
    const lines = [...document.querySelectorAll('.diff-line')].map((line) => line.textContent?.trimEnd());
    expect(lines).toEqual(['-a = 1', '+a = 2']);
    expect(screen.queryByRole('button', { name: 'Details' })).not.toBeInTheDocument();
  });

  it('says how many files it is for, before and after the answer', () => {
    const diff = { path: 'src/a.py', additions: 1, deletions: 0, patch: '@@ -0,0 +1 @@\n+x\n' };
    const change: ApprovalEvent = { ...pending, tool: 'Apply patch', tool_kind: 'edit', title: 'src/a.py +2 more', input: {}, diff };
    const { rerender } = draw(change);
    expect(card('Claude Code wants to edit a.py and 2 more')).toBeInTheDocument();
    expect(inFull()).toBe('3 files · +1 −0');
    // With the reason as its title as well.
    rerender(element({ ...change, reason: 'Freeze the clock' }));
    expect(inFull()).toBe('3 files · +1 −0');
    // Where there is no change to draw, nothing but this line has the name.
    rerender(element({ ...change, reason: 'Freeze the clock', diff: undefined }));
    expect(inFull()).toBe('src/a.py and 2 more');
    act(() => useSettings.setState({ language: 'zh-Hans' }));
    rerender(element(change));
    expect(card('Claude Code 想改 a.py 等 3 个文件')).toBeInTheDocument();
    expect(inFull()).toBe('3 个文件 · +1 −0');
    rerender(element(settled({ option_id: 'allow', by: 'remote' }, change)));
    expect(line()).toHaveTextContent('你允许了 · 改 a.py 等 3 个文件');
  });

  it('draws a change to several files one by one', () => {
    draw({ ...pending, tool: 'Apply patch', tool_kind: 'edit', title: threeFilesTitle, input: {}, diff: threeFiles });
    expect(card('Claude Code wants to edit package.json and 2 more')).toBeInTheDocument();
    expect(inFull()).toBe('3 files · +3 −3');
    expect(changed()).toEqual(['package.json +1 −1', 'clock.ts New +2 −0', 'seed.sql Deleted +0 −2']);
  });

  it('keeps the thing in sight when the title is the reason', () => {
    const url = 'https://docs.example.com/ping?v=2';
    draw({
      ...pending,
      tool: 'WebFetch',
      tool_kind: 'web',
      title: url,
      reason: 'Check how often to ping',
      input: { url, prompt: 'How often?' },
    });
    expect(card('Claude Code wants to open Check how often to ping')).toBeInTheDocument();
    expect(screen.getByText(url)).toBeInTheDocument();
  });

  it('lays out every argument of a tool nobody here knows, with nothing to press for it', () => {
    const input = { query: 'order by\n  created', limit: 50, deep: { a: [1, 2] }, 'hid\u200bden': 'x\u202ey' };
    draw({ ...pending, tool: 'mcp__db__search', tool_kind: 'mcp', title: 'search', input });
    expect(card('Claude Code wants to use search')).toBeInTheDocument();
    expect(inFull()).toBe('mcp__db__search');
    expect(laidOut()).toEqual(['query: order by\n  created', 'limit: 50', 'deep: {"a": [1, 2]}', 'hidU+200Bden: xU+202Ey']);
    expect(details()).not.toBeInTheDocument();
  });

  it('asks for no more room beside the name of an argument than a short one takes', () => {
    const input = { notify: true, project: '网关', body: 'After the clock jumps back.' };
    draw({ ...pending, tool: 'mcp__tracker__create_issue', tool_kind: 'mcp', title: 'create_issue', input });
    const room = [...document.querySelectorAll<HTMLElement>('.ask-value')].map((value) => value.style.flexBasis);
    expect(room).toEqual(['4ch', '4ch', '24ch']);
  });

  it('lays out what a change is given where it can draw none', () => {
    draw({
      ...pending,
      tool: 'NotebookEdit',
      tool_kind: 'edit',
      title: 'NotebookEdit',
      input: { notebook_path: '/w/a.ipynb', new_source: 'print(1)' },
    });
    expect(card('Claude Code wants to edit a.ipynb')).toBeInTheDocument();
    expect(laidOut()).toEqual(['new_source: print(1)']);
  });

  it('says in words what makes a command or a change more than it looks', () => {
    const command: ApprovalEvent = {
      ...pending,
      input: { command: COMMAND, dangerouslyDisableSandbox: true, run_in_background: true },
    };
    const { rerender } = draw(command);
    expect(notes()).toEqual(['Runs outside the sandbox', 'Keeps running in the background']);
    rerender(element(edit));
    expect(notes()).toEqual([
      'Also asks to write anywhere in ~/dev for the rest of the session',
      'Changes every match in the file',
    ]);
    act(() => useSettings.setState({ language: 'zh-Hans' }));
    rerender(element(command));
    expect(notes()).toEqual(['不在沙箱里运行', '会留在后台运行']);
    rerender(element(edit));
    expect(notes()).toEqual(['还想在本会话里写入 ~/dev 里的任何文件', '会改掉文件里所有相同的地方']);
  });

  it('lists the access an agent asks for, and says it again once it is answered', () => {
    const { rerender } = draw(access);
    expect(card('Claude Code asks for more access Install the browser the tests need')).toBeInTheDocument();
    expect(grants()).toEqual(['use the network', 'write to ~/Library/Caches']);
    expect(details()).not.toBeInTheDocument();
    rerender(element(settled({ option_id: 'allow', by: 'remote' }, access)));
    expect(line()).toHaveTextContent('You allowed · use the network, write to ~/Library/Caches');
    act(() => useSettings.setState({ language: 'zh-Hans' }));
    rerender(element(access));
    expect(card(/^Claude Code 想要更多权限/)).toBeInTheDocument();
    expect(grants()).toEqual(['访问网络', '写入 ~/Library/Caches']);
    // One it has no words for is laid out as it came.
    const unknown = { ...access, input: { permissions: { macos: { automation: true } } } };
    rerender(element(unknown));
    expect(grants()).toEqual([]);
    expect(laidOut()).toEqual(['permissions: {"macos": {"automation": true}}']);
    rerender(element(settled({ option_id: 'allow', by: 'remote' }, unknown)));
    expect(line()).toHaveTextContent('你允许了 · 更多权限');
  });

  it('keeps each name of a folder it would allow in one piece, and what hides in one in sight', () => {
    const folder = '/Users/me/dev/remote-control/do\u200bcs';
    const inNames = ['~/', 'dev/', 'remote-control/', 'doU+200Bcs'];
    const listed = { ...access, input: { permissions: { fileSystem: { read: null, write: [folder] } } } };
    const noted = { ...edit, input: { ...edit.input, replace_all: false, grantRoot: folder } };
    const { rerender } = draw(listed);
    expect(grants()).toEqual(['write to ~/dev/remote-control/doU+200Bcs']);
    expect(names('.ask-grants')).toEqual(inNames);
    expect(document.querySelector('.ask-grants .ask-unseen')).toHaveTextContent(/^U\+200B$/);
    rerender(element(noted));
    expect(notes()).toEqual(['Also asks to write anywhere in ~/dev/remote-control/doU+200Bcs for the rest of the session']);
    expect(names('.ask-note')).toEqual(inNames);
    expect(document.querySelector('.ask-note .ask-unseen')).toHaveTextContent(/^U\+200B$/);
    act(() => useSettings.setState({ language: 'zh-Hans' }));
    rerender(element(noted));
    expect(notes()).toEqual(['还想在本会话里写入 ~/dev/remote-control/doU+200Bcs 里的任何文件']);
    expect(names('.ask-note')).toEqual(inNames);
    rerender(element(listed));
    expect(grants()).toEqual(['写入 ~/dev/remote-control/doU+200Bcs']);
    expect(names('.ask-grants')).toEqual(inNames);
  });

  it('keeps each name of the file it is for in one piece, in the title and in full under it', () => {
    const file = { ...edit, title: 'how-to.md', input: { file_path: '/Users/me/dev/remote-control/do\u200bcs/how-to.md' } };
    const { rerender } = draw(file);
    expect(card('Claude Code wants to edit how-to.md')).toBeInTheDocument();
    expect(names('.ask-title')).toEqual(['how-to.md']);
    expect(inFull()).toBe('~/dev/remote-control/doU+200Bcs/how-to.md');
    expect(names('.ask-object')).toEqual(['~/', 'dev/', 'remote-control/', 'doU+200Bcs/', 'how-to.md']);
    expect(document.querySelector('.ask-object .ask-unseen')).toHaveTextContent(/^U\+200B$/);
    // A reason is no name, whatever it says, and the file is then named under it alone.
    rerender(element({ ...file, reason: 'Say how-to once', title: 'docs/how-to.md +2 more', input: {} }));
    expect(names('.ask-title')).toEqual([]);
    expect(inFull()).toBe('docs/how-to.md and 2 more');
    expect(names('.ask-object')).toEqual(['docs/', 'how-to.md']);
  });

  it.each([
    ['web', 'WebFetch', 'https://docs.example.com/how-to/ping', 'https://docs.example.com/how-to/ping'],
    ['mcp', 'mcp__how-to__a/b', 'a/b', 'mcp__how-to__a/b'],
  ] as const)('ends the lines of what is no path as those of any text: %s', (tool_kind, tool, title, whole) => {
    draw({ ...pending, tool, tool_kind, title, input: {} });
    expect(inFull()).toBe(whole);
    expect([...names('.ask-title'), ...names('.ask-object')]).toEqual([]);
  });

  it('leaves the words around a path as they are, and those that name none', () => {
    const special = (value: object) => ({ type: 'special', value });
    const entries = [
      { access: 'read', path: special({ kind: 'root' }) },
      { access: 'write', path: special({ kind: 'project_roots', subpath: null }) },
      { access: 'deny', path: special({ kind: 'project_roots', subpath: 'docs/how-to' }) },
    ];
    const asked = { ...access, input: { permissions: { network: { enabled: true }, fileSystem: { entries } } } };
    const { rerender } = draw(asked);
    expect(grants()).toEqual([
      'use the network',
      'read every file on the computer',
      'write to the project',
      'keep away from docs/how-to in the project',
    ]);
    expect(names('.ask-grants')).toEqual(['docs/', 'how-to']);
    act(() => useSettings.setState({ language: 'zh-Hans' }));
    rerender(element(asked));
    expect(grants()).toEqual(['访问网络', '读取这台电脑上的所有文件', '写入项目文件夹', '不碰项目里的 docs/how-to']);
    expect(names('.ask-grants')).toEqual(['docs/', 'how-to']);
  });

  it('leaves what makes no difference behind Details, with the name of the tool', async () => {
    const user = userEvent.setup();
    const input = { command: COMMAND, timeout: 120_000 };
    draw({ ...pending, input });
    expect(laidOut()).toEqual([]);
    expect(details()).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText(/120000/)).not.toBeInTheDocument();
    await user.click(details()!);
    expect(details()).toHaveAttribute('aria-expanded', 'true');
    expect(document.querySelector('.ask-tool')).toHaveTextContent('Bash');
    expect(document.querySelector('.ask-details pre')?.textContent).toBe(JSON.stringify(input, null, 2));
  });

  it('draws what the request hides behind Details, and copies it as it is', async () => {
    const user = userEvent.setup();
    const input = { command: 'echo safe\u202e # x', timeout: 5000 };
    draw({ ...pending, tool: 'Ba\u200bsh', input });
    await user.click(details()!);
    const box = document.querySelector<HTMLElement>('.ask-details')!;
    expect(box.querySelector('.ask-tool')).toHaveTextContent(/^BaU\+200Bsh$/);
    expect(box.querySelector('pre')?.textContent).toBe(JSON.stringify(input, null, 2).replace('\u202e', 'U+202E'));
    expect([...box.querySelectorAll('.ask-unseen')].map((part) => part.textContent)).toEqual(['U+200B', 'U+202E']);
    await user.click(within(box).getByRole('button', { name: 'Copy' }));
    expect(await navigator.clipboard.readText()).toBe(JSON.stringify(input, null, 2));
  });

  it('has nothing beside an ordinary command, its reason and its place', () => {
    draw({ ...pending, reason: 'Commit the fix', input: { command: COMMAND, description: 'Commit the fix' } });
    expect(details()).not.toBeInTheDocument();
    expect(laidOut()).toEqual([]);
    expect(document.querySelector('.ask-note')).toBeNull();
  });

  it('says it all in Chinese, but for what the agent and the computer wrote', () => {
    useSettings.setState({ language: 'zh-Hans' });
    draw({
      ...pending,
      options: [
        { id: 'allow', label: 'Allow', style: 'primary' },
        { id: 'x', label: 'Allow the whole folder', style: 'secondary' },
        { id: 'deny', label: 'Deny', style: 'danger' },
      ],
    });
    expect(card('Claude Code 想运行这条命令')).toBeInTheDocument();
    expect(optionNames()).toEqual(['允许一次', 'Allow the whole folder', '拒绝']);
  });

  it.runIf(fixturesAvailable())('draws the canonical requests, each with its options', () => {
    for (const name of ['events/approval.pending', 'app/session.event.approval']) {
      const read = readFixture<{ event?: ApprovalEvent; payload?: { event: ApprovalEvent } }>(`${name}.json`);
      const event = read.payload?.event ?? read.event ?? (read as unknown as ApprovalEvent);
      const { unmount } = draw(event);
      for (const option of event.options) {
        expect(screen.getByRole('button', { name: option.label })).toBeEnabled();
      }
      unmount();
    }
  });
});

describe('a long command', () => {
  // jsdom lays nothing out, so the height of a line and of the text are said here.
  const LINE = 22;
  const style = document.createElement('style');
  style.textContent = `pre { line-height: ${LINE}px }`;
  let lines = 0;
  beforeEach(() => {
    document.head.append(style);
    vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockImplementation(() => lines * LINE);
  });
  afterEach(() => {
    style.remove();
    vi.restoreAllMocks();
  });

  it('is folded, says how long it is, and opens whole', async () => {
    lines = 23;
    const user = userEvent.setup();
    draw(pending);
    const more = screen.getByRole('button', { name: 'Show more (23 lines)' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    await user.click(more);
    expect(screen.getByRole('button', { name: 'Show less' })).toHaveAttribute('aria-expanded', 'true');
  });

  it('is not folded while it fits', () => {
    lines = 8;
    draw(pending);
    expect(screen.queryByRole('button', { name: /Show more/ })).not.toBeInTheDocument();
  });

  it('loses no letter at the side, where nothing would say so', () => {
    const css = readFileSync(join(process.cwd(), 'src/features/chat/cards.css'), 'utf8');
    expect(css).toMatch(/\.ask-text\.folded \{[^}]*overflow: visible clip;\s*\}/);
    // Safari lets a word that is longer than the line run out of it by as much as this takes back.
    expect(css).not.toMatch(/text-indent:/);
  });

  it('may be an argument of a tool, each of which folds by itself', async () => {
    // The first and the last are short, and are not pushed out of sight by the one between them.
    vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockImplementation(function height(this: Element) {
      return (this.textContent ?? '').split('\n').length * LINE;
    });
    const user = userEvent.setup();
    const body = Array.from({ length: 30 }, (_, i) => `line ${i}`).join('\n');
    draw({ ...pending, tool: 'mcp__t__open', tool_kind: 'mcp', title: 'open', input: { to: 'all', body, force: true } });
    expect(laidOut()).toEqual(['to: all', `body: ${body}`, 'force: true']);
    const folded = () => [...document.querySelectorAll('.ask-text')].map((text) => text.classList.contains('folded'));
    expect(folded()).toEqual([true, true, true]);
    await user.click(screen.getByRole('button', { name: /^Show more \(\d+ lines\)$/ }));
    expect(folded()).toEqual([true, false, true]);
  });

  it('keeps its options in one piece, and counts its lines as they stand then', async () => {
    const command = 'cd gateway &&\n  uv run pytest --junitxml "out/junit\u200b-1.xml" &';
    linesEndInside('--junitxml');
    vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockImplementation(
      () => (document.querySelector('.ask-command .word-whole') ? 14 : 13) * LINE,
    );
    const user = userEvent.setup();
    draw({ ...pending, title: command, input: { command } });
    const words = [...document.querySelectorAll('.ask-command .word-whole')].map((word) => word.textContent);
    expect(words).toEqual(['--junitxml', '"out/junitU+200B-1.xml"']);
    expect(document.querySelector('.word-whole .ask-unseen')).toHaveTextContent(/^U\+200B$/);
    expect(screen.getByRole('button', { name: 'Show more (14 lines)' })).toBeInTheDocument();
    // What a line goes on in is set in by two characters more than the line, as it is without them.
    const set = [...document.querySelectorAll<HTMLElement>('.ask-line')].map((line) => line.style.getPropertyValue('--hang'));
    expect(set).toEqual(['2ch', '4ch']);
    await user.click(screen.getByRole('button', { name: 'Copy' }));
    expect(await navigator.clipboard.readText()).toBe(command);
  });
});

describe('a request the device cut', () => {
  const cut: ApprovalEvent = { ...pending, input_truncated: true };
  /** The parts of the line that says so: the stylesheet draws the dots between them. */
  const note = () => [...document.querySelectorAll('.ask-note > .facts > span')].map((part) => part.textContent);

  it('says so and fetches the whole of it', async () => {
    const user = userEvent.setup();
    const expandBlock = vi.fn().mockResolvedValue(undefined);
    useChat.setState({ expandBlock });
    draw(cut);
    expect(note()).toEqual(['Cut short, so not all of it is shown', 'Show everything']);
    await user.click(screen.getByRole('button', { name: 'Show everything' }));
    expect(expandBlock).toHaveBeenCalledWith(KEY, 'ap-1');
  });

  it.runIf(fixturesAvailable())('shows the part the device kept, and says so under it', () => {
    draw(readFixture<ApprovalEvent>('events/approval.input-truncated.json'));
    const words = card('Claude Code wants to run Write the migration guide').textContent;
    expect(words).toContain('Stop the workers before anything else');
    expect(words.indexOf('Cut short')).toBeGreaterThan(words.indexOf('compare the row counts'));
  });

  it('says the same of a change, and says it once', () => {
    const patch = '@@ -1 +1 @@\n-a = 1\n+a = 2';
    draw({
      ...pending,
      tool_kind: 'edit',
      title: 'Edit tokens.py',
      input: { file_path: '/Users/me/dev/web/tokens.py' },
      diff: { path: 'tokens.py', additions: 1, deletions: 1, patch, patch_truncated: true },
    });
    expect(screen.getByText('Cut short, so not all of it is shown')).toBeInTheDocument();
    expect(screen.queryByText(/truncated/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show everything' })).toBeInTheDocument();
  });

  it('has the files the cut left, and no count of the last one', () => {
    const patch = `${threeFiles.patch.slice(0, threeFiles.patch.indexOf('+export const later'))}\n…[truncated]`;
    draw({
      ...pending,
      tool: 'Apply patch',
      tool_kind: 'edit',
      title: threeFilesTitle,
      input: {},
      diff: { ...threeFiles, patch, patch_truncated: true },
    });
    expect(changed()).toEqual(['package.json +1 −1', 'clock.ts New']);
    // The title still counts all three, and the words under the cards say that some are missing.
    expect(card('Claude Code wants to edit package.json and 2 more')).toBeInTheDocument();
    expect(screen.getByText('Cut short, so not all of it is shown')).toBeInTheDocument();
  });

  it('says when that failed, and can be asked again', async () => {
    const user = userEvent.setup();
    useChat.setState({ expandBlock: vi.fn().mockRejectedValue(new Error('offline')) });
    draw(cut);
    await user.click(screen.getByRole('button', { name: 'Show everything' }));
    const failure = 'Could not load the full output.';
    expect((await screen.findByRole('alert')).textContent).toBe(failure);
    expect(note()).toEqual(['Cut short, so not all of it is shown', 'Show everything', failure]);
    expect(screen.getByRole('button', { name: 'Show everything' })).toBeEnabled();
  });

  it.each([true, false])('tells the transcript while the rest is on its way, whether it comes: %s', async (comes) => {
    const user = userEvent.setup();
    const opened = createOpened();
    let arrive = (): void => undefined;
    const rest = new Promise<void>((resolve, reject) => {
      arrive = () => (comes ? resolve() : reject(new Error('offline')));
    });
    useChat.setState({ expandBlock: () => rest });
    render(<OpenedContext value={opened}>{element(cut)}</OpenedContext>);
    await user.click(screen.getByRole('button', { name: 'Show everything' }));
    expect([...opened.getState().fetching]).toEqual(['ap-1']);
    expect(screen.getByRole('button', { name: 'Loading…' })).toBeDisabled();

    arrive();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Show everything' })).toBeEnabled());
    expect(opened.getState().fetching.size).toBe(0);
    expect(screen.queryAllByRole('alert')).toHaveLength(comes ? 0 : 1);
  });
});

describe('deciding', () => {
  it('offers exactly the options the request came with, accept first and reject last', () => {
    draw({ ...pending, options: [...pending.options].reverse() });
    expect(optionNames()).toEqual(['Allow once', 'Allow for this session', 'Deny']);
  });

  it('sends the opaque option id once, and takes no other press while it is on its way', async () => {
    const user = userEvent.setup();
    let arrive = (): void => {};
    const onDecide = vi.fn(() => new Promise<void>((resolve) => (arrive = resolve)));
    draw(pending, onDecide);

    const chosen = screen.getByRole('button', { name: 'Allow for this session' });
    await user.dblClick(chosen);
    expect(onDecide).toHaveBeenCalledExactlyOnceWith('req-1', 'allow_session');
    expect(chosen).toHaveAttribute('aria-busy', 'true');
    expect(chosen).toHaveFocus();
    for (const name of ['Allow once', 'Deny']) {
      expect(screen.getByRole('button', { name })).toBeDisabled();
    }

    await act(async () => arrive());
    expect(chosen).not.toHaveAttribute('aria-busy');
    expect(screen.getByRole('button', { name: 'Deny' })).toBeEnabled();
  });
});

describe('a settled approval', () => {
  it.each([
    ['allow', 'remote', `You allowed · run ${COMMAND}`],
    ['allow_session', 'remote', `You allowed · run ${COMMAND} · Allow for this session`],
    ['deny', 'remote', `You refused · run ${COMMAND}`],
    ['deny', 'terminal', `Answered in the terminal · run ${COMMAND} · Deny`],
    ['elsewhere', 'terminal', `Answered in the terminal · run ${COMMAND}`],
    ['allow', 'policy', `Answered by a rule · run ${COMMAND} · Allow once`],
  ] as const)('chosen as %s by %s is one line', (option_id, by, words) => {
    draw(settled({ option_id, by }));
    expect(line()).toHaveTextContent(words);
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
    expect(optionNames()).toEqual([]);
  });

  it.each([
    ['accept', `You allowed · run ${COMMAND}`, `你允许了 · 运行 ${COMMAND}`],
    ['cancel', `You refused · run ${COMMAND} · Stop the turn`, `你拒绝了 · 运行 ${COMMAND} · 停下这一轮`],
    ['reject-always', `You refused · run ${COMMAND} · Reject always`, `你拒绝了 · 运行 ${COMMAND} · 始终拒绝`],
    ['skip', `You answered · run ${COMMAND} · Skip this one`, `你回答了 · 运行 ${COMMAND} · Skip this one`],
  ])('never says that it was allowed where that is not known: %s', (option_id, english, chinese) => {
    const event = settled({ option_id, by: 'remote' }, {
      ...pending,
      options: [
        { id: 'accept', label: 'Approve', style: 'primary' },
        { id: 'cancel', label: 'Stop the turn', style: 'secondary' },
        { id: 'reject-always', label: 'Reject always', style: 'secondary' },
        { id: 'skip', label: 'Skip this one', style: 'secondary' },
      ],
    });
    const { rerender } = draw(event);
    expect(line().textContent).toBe(english);
    act(() => useSettings.setState({ language: 'zh-Hans' }));
    rerender(element(event));
    expect(line().textContent).toBe(chinese);
  });

  it('says when it is no longer needed, instead of letting it be answered', () => {
    draw({ ...pending, status: 'expired' });
    expect(line()).toHaveTextContent('No longer needed');
    expect(optionNames()).toEqual([]);
  });

  it('opens to everything that was asked, with nothing left to press', async () => {
    const user = userEvent.setup();
    draw(settled({ option_id: 'allow', by: 'remote' }, { ...pending, reason: 'Commit the fix' }));
    await user.click(line());
    expect(card('Claude Code wants to run Commit the fix')).toBeInTheDocument();
    expect(within(card(/Commit the fix/)).getByText(COMMAND)).toBeInTheDocument();
    expect(optionNames()).toEqual([]);
    await user.click(screen.getByRole('button', { expanded: true }));
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
  });

  it('says in Chinese who decided', () => {
    useSettings.setState({ language: 'zh-Hans' });
    draw(settled({ option_id: 'deny', by: 'terminal' }));
    expect(line()).toHaveTextContent(`已在终端里回答 · 运行 ${COMMAND} · 拒绝`);
  });

  it('is announced, and keeps the place of whoever decided by keyboard', async () => {
    const user = userEvent.setup();
    const { rerender, container } = draw(pending, vi.fn().mockResolvedValue(undefined));
    const announced = container.querySelector('[aria-live="polite"]');
    expect(announced).toBeEmptyDOMElement();

    screen.getByRole('button', { name: 'Deny' }).focus();
    await user.keyboard('{Enter}');
    rerender(element(settled({ option_id: 'deny', by: 'remote' })));
    expect(announced).toHaveTextContent('You refused');
    await waitFor(() => expect(line()).toHaveFocus());
  });

  it('takes no focus from anywhere else', () => {
    const { rerender } = draw(pending);
    rerender(element(settled({ option_id: 'deny', by: 'terminal' })));
    expect(document.body).toHaveFocus();
  });
});

describe('a plan to approve (A54)', () => {
  const plan: ApprovalEvent = {
    seq: 31,
    ts: 1_700_000_000_000,
    kind: 'approval',
    block_id: 'ap-plan',
    request_id: 'req-plan',
    tool: 'ExitPlanMode',
    tool_kind: 'other',
    title: 'Plan ready: Add retries',
    approval_kind: 'plan',
    input: { plan: '# Add retries\n\n- wrap the client\n' },
    status: 'pending',
    options: [
      { id: 'plan_accept_edits', label: 'Yes, auto-accept edits', style: 'primary' },
      { id: 'plan_manual', label: 'Yes, manually approve edits', style: 'secondary' },
      { id: 'plan_keep', label: 'No, keep planning', style: 'danger' },
    ],
  };

  it('shows the plan and the three choices, accept first', () => {
    draw(plan);
    expect(card('Claude Code has a plan')).toBeInTheDocument();
    expect(screen.getByText(/wrap the client/)).toBeInTheDocument();
    expect(optionNames()).toEqual([
      'Yes, auto-accept edits',
      'Yes, manually approve edits',
      'No, keep planning',
    ]);
  });

  it('gives the plan a title only where it does not open with it', () => {
    draw({ ...plan, input: { plan: '- wrap the client' } });
    expect(card('Claude Code has a plan Add retries')).toBeInTheDocument();
  });

  it('sends the approval option id alone', async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn(() => Promise.resolve());
    draw(plan, onDecide);
    await user.click(screen.getByRole('button', { name: 'Yes, manually approve edits' }));
    expect(onDecide).toHaveBeenCalledWith('req-plan', 'plan_manual', undefined);
  });

  it('asks what to change before keeping on planning, and sends it as the message', async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn(() => Promise.resolve());
    draw(plan, onDecide);
    await user.click(screen.getByRole('button', { name: 'No, keep planning' }));
    expect(onDecide).not.toHaveBeenCalled();
    expect(screen.getByRole('textbox', { name: 'What should Claude change?' })).toHaveFocus();
    await user.keyboard('  use a queue ');
    await user.click(screen.getByRole('button', { name: 'Send feedback' }));
    expect(onDecide).toHaveBeenCalledWith('req-plan', 'plan_keep', 'use a queue');
  });

  it('keeps on planning with no message when none is typed', async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn(() => Promise.resolve());
    draw(plan, onDecide);
    await user.click(screen.getByRole('button', { name: 'No, keep planning' }));
    await user.click(screen.getByRole('button', { name: 'Send feedback' }));
    expect(onDecide).toHaveBeenCalledWith('req-plan', 'plan_keep', undefined);
  });

  it('goes back to the choices from the feedback', async () => {
    const user = userEvent.setup();
    draw(plan);
    await user.click(screen.getByRole('button', { name: 'No, keep planning' }));
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(optionNames()).toHaveLength(3);
  });

  it('folds a long plan until asked to show it whole', async () => {
    const user = userEvent.setup();
    draw({ ...plan, input: { plan: Array.from({ length: 40 }, (_, i) => `- step ${i}`).join('\n') } });
    await user.click(screen.getByRole('button', { name: 'Show full plan' }));
    expect(screen.getByRole('button', { name: 'Collapse plan' })).toBeInTheDocument();
  });

  it('says when the device could not send all of it', () => {
    draw({ ...plan, plan_truncated: true });
    expect(screen.getByText('This plan is too long to show in full.')).toBeInTheDocument();
  });

  it.each([
    ['plan_accept_edits', 'You allowed · Add retries · Yes, auto-accept edits'],
    ['plan_keep', 'You refused · Add retries · No, keep planning'],
  ])('is one line once %s was chosen', (option_id, words) => {
    draw(settled({ option_id, by: 'remote' }, plan));
    expect(line()).toHaveTextContent(words);
    expect(optionNames()).toEqual([]);
  });

  it('counts asking for a shorter plan as turning this one down', () => {
    const shorten = { id: 'plan_shorten', label: 'Ask for a shorter plan', style: 'primary' as const };
    draw(settled({ option_id: 'plan_shorten', by: 'remote' }, { ...plan, options: [shorten] }));
    expect(line()).toHaveTextContent('You refused · Add retries · Ask for a shorter plan');
  });

  it("names the options in the reader's language and sends the same ids", async () => {
    useSettings.setState({ language: 'zh-Hans' });
    const user = userEvent.setup();
    const onDecide = vi.fn(() => Promise.resolve());
    draw(plan, onDecide);
    expect(card('Claude Code 写好了计划')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '是，自动接受编辑' }));
    expect(onDecide).toHaveBeenCalledWith('req-plan', 'plan_accept_edits', undefined);
  });
});
