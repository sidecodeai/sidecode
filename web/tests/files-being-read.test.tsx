/**
 * Files that are still being read, as those of a network drive or a cloud folder are for a while. A
 * computer from before A78 takes them inside the message, so they are read as soon as they are picked. One
 * has its place in the draft from the moment it is picked: it is seen there, it can be taken out, and
 * whatever would send it waits. If its place has gone by the time it has been read, because the draft
 * went or the person did, nothing becomes of it.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { claudeAgent, sessions } from '../mock/fixtures';
import { ChatPage } from '../src/features/chat/ChatPage';
import { Composer } from '../src/features/chat/Composer';
import { SEND_DELAY_MS } from '../src/features/chat/useImeGuard';
import type { Send } from '../src/features/chat/useQueuedEdit';
import { bytes } from '../src/lib/format';
import type { QuestionEvent, QueuedMessage, Session } from '../src/protocol/types';
import { useDevices } from '../src/stores/devices';
import { useDrafts } from '../src/stores/drafts';
import { keyOf, useSessions } from '../src/stores/sessions';
import { signOut } from '../src/stores/signOut';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { olderComputers } from './olderComputers';
import { contentOf, pick, slowDisk } from './slowDisk';
import { answering, begin, field as firstWords, freshTab, openStart, settled } from './startPage';

const link = vi.hoisted(() => ({ rpc: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: link.rpc,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const here: Session = { ...sessions[0]!, title: 'Fix the login', state: 'idle', turn: null };
const other: Session = { ...here, session_id: 'ses-other', title: 'Bump Vite' };

const nativeScrollTo = HTMLElement.prototype.scrollTo;

beforeAll(() => {
  // jsdom does not scroll; the files are in the composer.
  HTMLElement.prototype.scrollTo = (() => undefined) as HTMLElement['scrollTo'];
});

afterAll(() => {
  HTMLElement.prototype.scrollTo = nativeScrollTo;
});

let disk: ReturnType<typeof slowDisk>;
let user: ReturnType<typeof userEvent.setup>;

beforeEach(() => {
  disk = slowDisk();
  user = userEvent.setup();
  link.rpc.mockReset();
  link.rpc.mockImplementation(answering());
  freshTab();
  useDevices.setState({ devices: olderComputers });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const round = () => document.querySelector<HTMLButtonElement>('.composer .round-btn')!;
const attached = () =>
  [...document.querySelectorAll('.composer-file .file-name')].map((name) => name.textContent);
const chip = (name: string) => screen.getByText(name).closest<HTMLElement>('.composer-file')!;
const takeOut = (name: string) =>
  user.click(screen.getByRole('button', { name: strings.a11y.choice(strings.common.remove, name) }));
const said = () => screen.queryAllByRole('alert').map((line) => line.textContent);
const asked = (type: string) =>
  link.rpc.mock.calls.filter(([name]) => name === type).map(([, params]) => params as unknown);
/** What of a file goes out with a message. */
const sentFile = (name: string) => ({ name, mime: 'text/plain', data_base64: contentOf(name) });

/** Enter, and long enough for a plain one to count. */
async function enter(keys = '{Enter}'): Promise<void> {
  await user.keyboard(keys);
  await act(() => new Promise<void>((resolve) => setTimeout(resolve, SEND_DELAY_MS + 20)));
}

function waits(): void {
  expect(round()).toHaveAccessibleName(strings.compose.readingFiles);
  expect(round()).toHaveAttribute('aria-busy', 'true');
}

describe('a file picked in a conversation', () => {
  /** Its page, with another conversation one click away. */
  function openChat(): void {
    useSessions.setState({
      sessions: { [keyOf(here)]: here, [keyOf(other)]: other },
      loaded: true,
      agentFilter: null,
    });
    useDevices.setState({ devices: [{ ...olderComputers[0]!, agents: [claudeAgent] }] });
    render(
      <MemoryRouter initialEntries={[`/sessions/${keyOf(here)}`]}>
        <Routes>
          <Route path="/sessions/:deviceId/:sessionId" element={<ChatPage />} />
        </Routes>
      </MemoryRouter>,
    );
  }
  const goTo = ({ title }: Session) => user.click(screen.getByRole('button', { name: new RegExp(title) }));

  beforeEach(openChat);

  it('is there at once, says that it is being read, and is waited for', async () => {
    await user.type(field(), 'look at this');
    pick('trace.log');
    expect(chip('trace.log')).toHaveTextContent(strings.compose.reading);
    waits();
    await user.click(round());
    await user.click(field());
    await enter();
    expect(asked('session.send')).toEqual([]);
    expect(field()).toHaveValue('look at this');

    await disk.hands('trace.log');
    expect(chip('trace.log')).toHaveTextContent(bytes(2));
    expect(chip('trace.log')).not.toHaveTextContent(strings.compose.reading);
    await user.click(round());
    expect(asked('session.send')).toEqual([
      expect.objectContaining({ text: 'look at this', attachments: [sentFile('trace.log')] }),
    ]);
  });

  it('keeps its place among others that are quicker', async () => {
    pick('slow.log', 'quick.log');
    pick('last.log');
    for (const name of ['last.log', 'quick.log', 'slow.log']) {
      waits();
      await disk.hands(name);
      expect(attached()).toEqual(['slow.log', 'quick.log', 'last.log']);
    }
    await user.click(round());
    expect(asked('session.send')).toEqual([
      expect.objectContaining({ attachments: ['slow.log', 'quick.log', 'last.log'].map(sentFile) }),
    ]);
  });

  it('can be taken out if that takes too long, and does not turn up afterwards', async () => {
    await user.type(field(), 'never mind the log');
    pick('trace.log');
    await takeOut('trace.log');
    expect(round()).toHaveAccessibleName(strings.compose.send);

    await disk.hands('trace.log');
    expect(attached()).toEqual([]);
    await user.click(round());
    expect(asked('session.send')).toEqual([expect.objectContaining({ text: 'never mind the log' })]);
    expect(asked('session.send')[0]).not.toHaveProperty('attachments');
  });

  it('is told of if it cannot be read, each one, and the others go without it', async () => {
    pick('one.log', 'two.log', 'three.log');
    await disk.loses('one.log');
    await disk.hands('two.log');
    await disk.loses('three.log');

    expect(said()).toEqual([
      expect.stringContaining(strings.compose.attachFailed('one.log')),
    ]);
    expect(said()[0]).toContain(strings.compose.attachFailed('three.log'));
    expect(attached()).toEqual(['two.log']);
    expect(round()).toHaveAccessibleName(strings.compose.send);
  });

  it('is there for whoever went to another conversation meanwhile, and not in that one', async () => {
    pick('trace.log');
    await goTo(other);
    expect(attached()).toEqual([]);
    expect(round()).toHaveAccessibleName(strings.compose.send);
    await disk.hands('trace.log');
    expect(attached()).toEqual([]);

    await goTo(here);
    expect(attached()).toEqual(['trace.log']);
    expect(round()).toBeEnabled();
  });

  it('is told of there as well if it cannot be read, and in the other one is not', async () => {
    pick('trace.log');
    await goTo(other);
    await disk.loses('trace.log');
    expect(said()).toEqual([]);

    await goTo(here);
    expect(attached()).toEqual([]);
    expect(said()).toEqual([expect.stringContaining(strings.compose.attachFailed('trace.log'))]);
  });

  it('is nobody’s once the account has signed out', async () => {
    pick('trace.log', 'notes.md');
    await user.type(field(), 'look at these');
    act(signOut);
    await disk.hands('trace.log');
    await disk.loses('notes.md');
    expect(useDrafts.getState().drafts).toEqual({});
  });
});

describe('a file picked while the field is about something else', () => {
  const QUEUED: QueuedMessage = { id: 'q-1', text: 'Then run the full test suite.', ts: 1_000 };
  const QUESTION = {
    seq: 4,
    ts: 1,
    kind: 'question',
    block_id: 'q-block',
    request_id: 'req-1',
    status: 'pending',
    questions: [{ id: 'q1', prompt: 'Which branch?', options: [], multi: false, allow_text: true }],
  } as unknown as QuestionEvent;

  function setup({ question = null }: { question?: QuestionEvent | null } = {}) {
    const calls = {
      onSend: vi.fn<Send>().mockResolvedValue(undefined),
      onAnswer: vi.fn().mockResolvedValue(undefined),
      onStop: vi.fn(),
    };
    render(
      <Composer
        session={{ ...here, state: question ? 'needs_input' : 'running' }}
        agent={claudeAgent}
        deviceOnline
        queue={[QUEUED]}
        question={question}
        sttEnabled={false}
        onSetOption={vi.fn()}
        onRemoveQueued={vi.fn()}
        onTakeQueued={() => Promise.resolve()}
        onTakeover={vi.fn()}
        stopping={false}
        {...calls}
      />,
    );
    return calls;
  }

  const editQueued = async () => {
    await user.click(screen.getByRole('button', { name: strings.composer.upNextCount(1) }));
    await user.click(screen.getByRole('button', { name: QUEUED.text }));
    expect(await screen.findByText(strings.composer.editingQueued)).toBeInTheDocument();
  };

  it('leaves Stop within reach, and nothing that would send without it', async () => {
    const { onStop } = setup();
    expect(round()).toHaveAccessibleName(strings.compose.stop);
    pick('trace.log');
    waits();
    await user.click(screen.getByRole('button', { name: strings.compose.more }));
    expect(screen.queryByRole('button', { name: strings.compose.now })).toBeNull();
    await user.click(screen.getByRole('button', { name: strings.compose.stop }));
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('holds up no answer, which carries no files', async () => {
    const { onAnswer } = setup({ question: QUESTION });
    pick('trace.log');
    await user.type(field(), 'main');
    expect(round()).toHaveAccessibleName(strings.compose.sendAnswer);
    await user.click(round());
    expect(onAnswer).toHaveBeenCalledExactlyOnceWith('req-1', { q1: 'main' });
    expect(attached()).toEqual(['trace.log']);
  });

  it('belongs to the draft that waits aside for a queued message, and comes back with it', async () => {
    const { onSend } = setup();
    await user.type(field(), 'half a thought');
    pick('trace.log', 'notes.md');
    await editQueued();
    expect(attached()).toEqual([]);
    expect(round()).toHaveAccessibleName(strings.compose.send);
    await disk.hands('trace.log');
    expect(attached()).toEqual([]);

    await user.click(round());
    expect(onSend).toHaveBeenCalledExactlyOnceWith(QUEUED.text, [], 'queue', QUEUED.ts);
    expect(field()).toHaveValue('half a thought');
    expect(attached()).toEqual(['trace.log', 'notes.md']);
    waits();
    await disk.hands('notes.md');
    expect(round()).toHaveAccessibleName(strings.compose.send);
  });

  it('goes with an edit that is given up', async () => {
    setup();
    await editQueued();
    pick('trace.log');
    waits();
    await user.click(screen.getByRole('button', { name: strings.common.cancel }));
    await disk.hands('trace.log');
    expect(screen.queryByText(strings.composer.editingQueued)).toBeNull();
    expect(attached()).toEqual([]);
  });
});

describe('a file picked for a new session', () => {
  beforeEach(async () => {
    openStart();
    await settled();
  });

  it.each([
    ['the button', () => user.click(begin())],
    ['Enter', () => enter()],
    ['the shortcut', () => enter('{Meta>}{Enter}{/Meta}')],
  ])('goes along with it, so nothing starts by %s before it has been read', async (_by, press) => {
    await user.type(firstWords(), 'look at this');
    pick('trace.log');
    expect(chip('trace.log')).toHaveTextContent(strings.compose.reading);
    waits();
    await user.click(round());
    act(() => firstWords().focus());
    await enter();
    await enter('{Meta>}{Enter}{/Meta}');
    expect(asked('session.create')).toEqual([]);

    await disk.hands('trace.log');
    await press();
    await waitFor(() => expect(asked('session.send')).toHaveLength(1));
    expect(asked('session.create')).toHaveLength(1);
    expect(asked('session.send')).toEqual([
      expect.objectContaining({ text: 'look at this', attachments: [sentFile('trace.log')] }),
    ]);
  });

  it('can be taken out of its way', async () => {
    pick('trace.log');
    await takeOut('trace.log');
    await user.click(begin());
    await waitFor(() => expect(asked('session.create')).toHaveLength(1));
    await disk.hands('trace.log');
    expect(asked('session.send')).toEqual([]);
    expect(useDrafts.getState().drafts).toEqual({});
  });

  it('is not on the page of the next account', async () => {
    pick('trace.log');
    act(signOut);
    act(freshTab);
    await disk.hands('trace.log');
    expect(attached()).toEqual([]);
    expect(useDrafts.getState().drafts).toEqual({});
  });
});
