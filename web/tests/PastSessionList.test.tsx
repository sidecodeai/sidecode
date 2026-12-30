/**
 * A81 — the list behind `/resume` in the composer (`docs/DESIGN.md` § "The composer"): what opens it and puts
 * it away, what its rows say, and how a session is opened from it. What it asks for is in
 * `past-sessions.test.ts`.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent, { type UserEvent } from '@testing-library/user-event';
import type { ComponentProps } from 'react';
import { claudeAgent, commandsFor, piAgent } from '../mock/fixtures';
import type { PastSessionsResult } from '../src/protocol/frames';
import type { PastSession, Session } from '../src/protocol/types';
import { useDrafts } from '../src/stores/drafts';
import { useSessions } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, KEY, session as opened, typed } from './inputHistoryChat';
import { pressClock } from './pressClock';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({ rpc: rpcMock, getSocket: () => null, setSocket: () => undefined }));

const { Composer } = await import('../src/features/chat/Composer');

const HOUR = 3_600_000;
const session: Session = { ...opened, agent: 'claude' };
const past = (session_id: string, title: string, over: Partial<PastSession> = {}): PastSession => ({
  session_id,
  agent: 'claude',
  cwd: '/Users/me/dev/gateway',
  title,
  updated_at: Date.now() - 3 * HOUR - 1_000,
  listed: false,
  ...over,
});
const LISTED = past('listed', 'Trim the session index', { listed: true });
const FOUND = [
  past(session.session_id, 'The conversation itself', { listed: true }),
  past('older', 'Fix the auth test'),
  past('nameless', '', { cwd: '/Users/me/dev/scratch', updated_at: Date.now() - 30 * HOUR }),
  LISTED,
];

/** What the computer answers with, and what it answers `session.open` with once it does. */
let page: () => Promise<PastSessionsResult>;
let bringBack: { answer: () => Promise<void>; refuse: () => Promise<void> };
let clock: ReturnType<typeof pressClock>;
let user: UserEvent;
const did = {
  onSend: vi.fn().mockResolvedValue(undefined),
  onRunCommand: vi.fn().mockResolvedValue(undefined),
  onOpenSession: vi.fn(),
};

const composer = (props: Partial<ComponentProps<typeof Composer>> = {}) => (
  <Composer
    session={session}
    agent={claudeAgent}
    deviceOnline
    queue={[]}
    question={null}
    sttEnabled={false}
    commands={commandsFor('claude')}
    onAnswer={vi.fn()}
    onSetOption={vi.fn()}
    onRemoveQueued={vi.fn()}
    onTakeover={vi.fn()}
    stopping={false}
    onStop={vi.fn()}
    {...did}
    {...props}
  />
);

const list = () => screen.queryByRole('listbox', { name: strings.compose.pastSessions });
const rows = () => screen.queryAllByRole('option').map((row) => row.textContent);
const marked = () => screen.getByRole('option', { selected: true }).textContent;
const write = (text: string) => fireEvent.change(field(), { target: { value: text } });
const press = (name: string) => user.click(screen.getByRole('button', { name }));
const send = () => press(strings.compose.send);
const asked = (type: string) => rpcMock.mock.calls.filter(([name]) => name === type).map(([, params]) => params);

/** The list as `/resume ` opens it, with what the computer has found. */
async function search(props: Partial<ComponentProps<typeof Composer>> = {}) {
  const view = render(composer(props));
  field().focus();
  write('/resume ');
  await screen.findAllByRole('option');
  return view;
}

beforeEach(() => {
  vi.clearAllMocks();
  clock = pressClock();
  user = userEvent.setup();
  page = async () => ({ sessions: FOUND });
  rpcMock.mockReset();
  rpcMock.mockImplementation((type: string, params: { session_id: string }) => {
    if (type === 'device.sessions') return page();
    return new Promise((resolve, reject) => {
      bringBack = {
        answer: () => act(async () => resolve({ session: { ...session, session_id: params.session_id } })),
        refuse: () => act(async () => reject(new Error('gone'))),
      };
    });
  });
  hold([typed(1, 'fix the flaky test')]);
  useSessions.setState({ sessions: { [KEY]: session } });
});

describe('the list', () => {
  it('opens in the place of the commands once their row is taken', async () => {
    render(composer());
    field().focus();
    await user.keyboard('/res{Enter}');
    expect(field()).toHaveValue('/resume ');
    expect(screen.queryByRole('listbox', { name: strings.commands.menu })).toBeNull();
    expect(screen.queryByRole('note')).toBeNull();
    await waitFor(() => expect(list()).toBeInTheDocument());
    expect(field()).toHaveFocus();
  });

  it('has the title, the folder and the time of each, and not the conversation itself', async () => {
    await search();
    expect(rows()).toEqual([
      'Fix the auth test gateway · 3h ago',
      `${strings.sessions.untitled} scratch · yesterday`,
      'Trim the session index gateway · 3h ago',
    ]);
    expect(field()).toHaveAttribute('aria-controls', list()!.id);
    expect(field()).toHaveAttribute(
      'aria-activedescendant',
      screen.getByRole('option', { selected: true }).id,
    );
  });

  it('has the spinner alone while the first page is read', () => {
    page = () => new Promise(() => undefined);
    render(composer());
    write('/resume ');
    expect(screen.getByRole('status')).toHaveTextContent(strings.common.loading);
    expect(document.querySelector('.command-menu .spinner')).toBeInTheDocument();
    expect(rows()).toEqual([]);
    expect(field()).toHaveAttribute('aria-expanded', 'false');
  });

  it('says that there is none, and that none has these words', async () => {
    page = async () => ({ sessions: [] });
    render(composer());
    write('/resume ');
    expect(await screen.findByText(strings.compose.noPastSessions)).toBeInTheDocument();
    write('/resume nothing like it');
    expect(await screen.findByText(strings.compose.noPastMatch)).toBeInTheDocument();
    expect(asked('device.sessions').at(-1)).toMatchObject({ query: 'nothing like it' });
  });

  it.each([
    ['a press', () => press(strings.files.again)],
    ['Enter', () => user.keyboard('{Enter}')],
    ['Send', send],
  ])('says that it could not be read, and tries again with %s', async (_, retry) => {
    page = async () => Promise.reject(new Error('gone'));
    render(composer());
    field().focus();
    write('/resume ');
    expect(await screen.findByText(strings.compose.pastFailed)).toBeInTheDocument();
    page = async () => ({ sessions: FOUND });
    await retry();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(screen.queryByText(strings.compose.pastFailed)).toBeNull();
    expect(field()).toHaveFocus();
  });

  it('is put away by Escape until the words change, and Send has it back', async () => {
    await search();
    await user.keyboard('{Escape}');
    expect(list()).toBeNull();
    expect(screen.queryByRole('note')).toBeNull();
    expect(field()).toHaveValue('/resume ');

    await send();
    await waitFor(() => expect(list()).toBeInTheDocument());
    expect(field()).toHaveFocus();
    expect(did.onOpenSession).not.toHaveBeenCalled();

    await user.keyboard('{Escape}');
    expect(list()).toBeNull();
    await user.keyboard('auth');
    await waitFor(() => expect(list()).toBeInTheDocument());
  });

  it('goes with the words, and while the field is for something else', async () => {
    const { rerender } = await search();
    rerender(composer({ deviceOnline: false }));
    expect(list()).toBeNull();
    rerender(composer());
    await waitFor(() => expect(list()).toBeInTheDocument());
    write('resume it');
    expect(list()).toBeNull();
  });

  it('reads the next page as the end comes in sight', async () => {
    const many = Array.from({ length: 8 }, (_, at) => past(`p${at}`, `Session ${at}`));
    page = async () => ({ sessions: many, next: 'after-8' });
    await search();
    const box = document.querySelector('.past-list')!;
    const at = (scrollTop: number) => {
      Object.defineProperties(box, {
        scrollHeight: { configurable: true, value: 800 },
        clientHeight: { configurable: true, value: 300 },
        scrollTop: { configurable: true, value: scrollTop },
      });
      fireEvent.scroll(box);
    };
    at(100);
    expect(asked('device.sessions')).toHaveLength(1);

    page = async () => ({ sessions: [past('last', 'The last one')] });
    at(450);
    expect(asked('device.sessions').at(-1)).toMatchObject({ cursor: 'after-8' });
    await waitFor(() => expect(rows()).toHaveLength(9));
  });
});

describe('the keys', () => {
  it('go round the ends of a whole list', async () => {
    await search();
    expect(marked()).toContain('Fix the auth test');
    await user.keyboard('{ArrowUp}');
    expect(marked()).toContain('Trim the session index');
    await user.keyboard('{ArrowDown}{ArrowDown}');
    expect(marked()).toContain(strings.sessions.untitled);
  });

  it('do not go past an end that has more behind it, which they ask for', async () => {
    const many = Array.from({ length: 8 }, (_, at) => past(`p${at}`, `Session ${at}`));
    page = async () => ({ sessions: many, next: 'after-8' });
    await search();
    page = () => new Promise(() => undefined);
    await user.keyboard('{ArrowUp}');
    expect(marked()).toContain('Session 0');
    await user.keyboard('{ArrowDown>6/}');
    expect(asked('device.sessions')).toHaveLength(1);
    await user.keyboard('{ArrowDown}');
    expect(marked()).toContain('Session 7');
    expect(asked('device.sessions')).toHaveLength(2);
    await user.keyboard('{ArrowDown}');
    expect(marked()).toContain('Session 7');
  });

  it('are the list’s while it has no rows, too', () => {
    page = () => new Promise(() => undefined);
    render(composer());
    field().focus();
    write('/resume ');
    expect(fireEvent.keyDown(field(), { key: 'ArrowUp' })).toBe(false);
    expect(field()).toHaveValue('/resume ');
  });

  it('begin at the first row of other words', async () => {
    await search();
    await user.keyboard('{ArrowDown}{ArrowDown}');
    write('/resume auth');
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(marked()).toContain('Fix the auth test');
  });
});

describe('opening', () => {
  it.each([
    ['Enter', () => user.keyboard('{ArrowUp}{Enter}')],
    [
      'Send',
      async () => {
        await user.keyboard('{ArrowUp}');
        await send();
      },
    ],
    ['a press', () => user.click(screen.getByText(LISTED.title))],
  ])('goes with %s straight to a session of the list, and leaves an empty field', async (_, act) => {
    await search();
    await act();
    await waitFor(() => expect(did.onOpenSession).toHaveBeenCalledExactlyOnceWith('listed'));
    expect(asked('session.open')).toEqual([]);
    expect(field()).toHaveValue('');
    expect(did.onSend).not.toHaveBeenCalled();
    expect(did.onRunCommand).not.toHaveBeenCalled();
  });

  it('waits for the computer with any other: a spinner on its row, and no other press', async () => {
    await search();
    await user.keyboard('{Enter}');
    expect(asked('session.open')).toEqual([
      { device_id: session.device_id, agent: 'claude', session_id: 'older' },
    ]);
    const row = screen.getByRole('option', { name: /Fix the auth test/ });
    expect(row).toHaveAttribute('aria-busy', 'true');
    expect(row.querySelector('.spinner')).toBeInTheDocument();
    await user.click(screen.getByText(LISTED.title));
    expect(did.onOpenSession).not.toHaveBeenCalled();
    expect(field()).toHaveValue('/resume ');

    await bringBack.answer();
    expect(did.onOpenSession).toHaveBeenCalledExactlyOnceWith('older');
    expect(field()).toHaveValue('');
  });

  it('says that it could not, and leaves the list to choose from', async () => {
    await search();
    await user.keyboard('{Enter}');
    await bringBack.refuse();
    expect(screen.getByRole('alert')).toHaveTextContent(strings.compose.pastOpenFailed);
    expect(field()).toHaveValue('/resume ');
    expect(rows()).toHaveLength(3);
    expect(document.querySelector('.past-row .spinner')).toBeNull();
  });

  it('is not what an Enter does that is still held', async () => {
    await search();
    fireEvent.keyDown(field(), { key: 'Enter', repeat: true });
    expect(asked('session.open')).toEqual([]);
  });

  it('opens nothing for words whose answer is not there yet', async () => {
    await search();
    page = () => new Promise(() => undefined);
    write('/resume index');
    await user.keyboard('{Enter}');
    await send();
    expect(asked('session.open')).toEqual([]);
    expect(did.onOpenSession).not.toHaveBeenCalled();
    expect(field()).toHaveValue('/resume index');
  });

  it('goes nowhere once the page was left', async () => {
    const { unmount } = await search();
    await user.keyboard('{Enter}');
    unmount();
    await bringBack.answer();
    expect(did.onOpenSession).not.toHaveBeenCalled();
  });

  it('brings back the draft that waits behind a walk, and holds Send over it', async () => {
    render(composer());
    field().focus();
    write('half a thought');
    fireEvent.keyDown(field(), { key: 'ArrowUp' });
    write('/resume ');
    await screen.findAllByRole('option');
    await user.keyboard('{ArrowUp}{Enter}');
    await waitFor(() => expect(did.onOpenSession).toHaveBeenCalledOnce());
    expect(field()).toHaveValue('half a thought');
    await send();
    expect(did.onSend).not.toHaveBeenCalled();
    clock.later();
    await send();
    expect(did.onSend).toHaveBeenCalledOnce();
  });

  it('leaves the files of the draft where they are', async () => {
    const file = { name: 'trace.log', mime: 'text/plain', size: 1, data_base64: 'eA==' };
    useDrafts.getState().addAttachments(KEY, [file]);
    await search();
    await user.keyboard('{ArrowUp}{Enter}');
    await waitFor(() => expect(did.onOpenSession).toHaveBeenCalledOnce());
    expect(useDrafts.getState().drafts[KEY]).toMatchObject({ text: '', attachments: [file] });
  });
});

describe('/resume without its list', () => {
  it('has it opened by Send', async () => {
    render(composer());
    write('/resume');
    await user.click(field());
    await user.keyboard('{Escape}');
    await send();
    expect(field()).toHaveValue('/resume ');
    await waitFor(() => expect(list()).toBeInTheDocument());
  });

  it('has it opened by Send too where it was sent before and is only looked at', async () => {
    hold([typed(1, '/resume auth')]);
    render(composer());
    field().focus();
    fireEvent.keyDown(field(), { key: 'ArrowUp' });
    expect(field()).toHaveValue('/resume auth');
    expect(list()).toBeNull();
    await send();
    await waitFor(() => expect(list()).toBeInTheDocument());
    expect(asked('device.sessions').at(-1)).toMatchObject({ query: 'auth' });
  });

  it('is the terminal’s where the agent has no past sessions to look through', async () => {
    const capabilities = piAgent.capabilities.filter((one) => one !== 'past_sessions');
    const agent = { ...piAgent, agent: 'claude', capabilities };
    render(composer({ agent, commands: [] }));
    write('/resume ');
    expect(document.querySelector('.command-menu')).toBeNull();
    await send();
    expect(screen.getByRole('alert')).toHaveTextContent('/resume works only in the terminal.');
    expect(asked('device.sessions')).toEqual([]);
  });
});
