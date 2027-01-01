/**
 * The files of a draft that waits behind an input of the past (`docs/DESIGN.md` § "The composer", **Up and
 * Down walk through what was sent**). They stay with the draft whatever is sent meanwhile, and a file
 * attached meanwhile is for what the field holds. The words of the walk are in `input-history.test.tsx`.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { SEND_DELAY_MS } from '../src/features/chat/useImeGuard';
import type { Send } from '../src/features/chat/useQueuedEdit';
import { RequestError } from '../src/lib/ws';
import type { Command, Session } from '../src/protocol/types';
import { useDrafts } from '../src/stores/drafts';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, KEY, session, typed } from './inputHistoryChat';
import { pressClock } from './pressClock';
import { contentOf, pick, slowDisk } from './slowDisk';

vi.mock('../src/lib/gateway', () => ({
  rpc: () => Promise.resolve({}),
  getSocket: () => null,
  setSocket: () => undefined,
}));

const { Composer } = await import('../src/features/chat/Composer');

const OLDEST = 'run the tests';
const PAST = 'fix the flaky test';
const MINE = 'what does CI say?';
const COMPACT = { name: 'compact', description: 'Make room', argument_hint: null } as unknown as Command;
const WORKING: Session = { ...session, state: 'running', turn: { turn_id: 'turn-1', started_at: 1 } };

let clock: ReturnType<typeof pressClock>;
let disk: ReturnType<typeof slowDisk>;
let onSend: ReturnType<typeof vi.fn<Send>>;
let onRunCommand: ReturnType<typeof vi.fn<(name: string, argument?: string) => Promise<void>>>;

function open(shown: Session = session) {
  const view = render(
    <Composer
      session={shown}
      agent={claudeAgent}
      deviceOnline
      queue={[]}
      question={null}
      sttEnabled={false}
      commands={[COMPACT]}
      onSend={onSend}
      onRunCommand={onRunCommand}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={false}
      onStop={vi.fn()}
    />,
  );
  field().focus();
  return view;
}

const write = (text: string) => fireEvent.change(field(), { target: { value: text } });
const up = () => fireEvent.keyDown(field(), { key: 'ArrowUp' });
const down = () => fireEvent.keyDown(field(), { key: 'ArrowDown' });
/** Enter, with the moment that it waits for an input method. */
const enter = () =>
  act(async () => {
    fireEvent.keyDown(field(), { key: 'Enter' });
    await new Promise((resolve) => setTimeout(resolve, SEND_DELAY_MS + 10));
  });

/** Files that have been read by the time the test goes on. */
async function attach(...names: string[]): Promise<void> {
  pick(...names);
  for (const name of names) await disk.hands(name);
}
const attached = () =>
  [...document.querySelectorAll('.composer-file .file-name')].map((name) => name.textContent);
const round = () => document.querySelector<HTMLButtonElement>('.composer .round-btn')!;
/** What has gone to the agent: the words, the names of the files and the mode. */
const sent = () =>
  onSend.mock.calls.map(([text, files, mode]) => [text, files.map(({ name }) => name), mode]);

beforeEach(() => {
  clock = pressClock();
  disk = slowDisk();
  onSend = vi.fn<Send>().mockResolvedValue(undefined);
  onRunCommand = vi.fn().mockResolvedValue(undefined);
  hold([typed(1, OLDEST), typed(2, PAST)]);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('what is sent over a draft that waits', () => {
  it('takes none of its files, which are there for the draft', async () => {
    open();
    write(MINE);
    await attach('one.log', 'two.log');
    up();
    expect(field()).toHaveValue(PAST);
    expect(attached()).toEqual(['one.log', 'two.log']);

    await enter();
    expect(sent()).toEqual([[PAST, [], 'auto']]);
    expect(field()).toHaveValue(MINE);
    expect(attached()).toEqual(['one.log', 'two.log']);

    clock.later();
    await enter();
    expect(sent()[1]).toEqual([MINE, ['one.log', 'two.log'], 'auto']);
    expect(attached()).toEqual([]);
  });

  it('comes back in front of it if it is refused, and its files were never away', async () => {
    let refuse: () => void = () => undefined;
    onSend.mockImplementation(
      () =>
        new Promise((_, reject) => {
          refuse = () => reject(new RequestError({ code: 'conflict', message: '' }));
        }),
    );
    open();
    write(MINE);
    await attach('one.log', 'two.log');
    up();
    await enter();
    expect(attached()).toEqual(['one.log', 'two.log']);

    await act(async () => refuse());
    expect(field()).toHaveValue(`${PAST}\n\n${MINE}`);
    expect(attached()).toEqual(['one.log', 'two.log']);
  });

  it('waits for none of them, and one that is still being read comes to the draft', async () => {
    open();
    write(MINE);
    pick('slow.log');
    expect(round()).toHaveAccessibleName(strings.compose.readingFiles);
    up();
    expect(round()).toHaveAccessibleName(strings.compose.send);
    await enter();
    expect(sent()).toEqual([[PAST, [], 'auto']]);
    expect(attached()).toEqual(['slow.log']);
    expect(round()).toHaveAccessibleName(strings.compose.readingFiles);

    await disk.hands('slow.log');
    clock.later();
    await enter();
    expect(onSend.mock.lastCall?.slice(0, 2)).toEqual([
      MINE,
      [expect.objectContaining({ name: 'slow.log', data_base64: contentOf('slow.log') })],
    ]);
  });

  it('leaves it a file that has been read meanwhile, which moves no caret', async () => {
    open();
    write(MINE);
    pick('slow.log');
    up();
    field().setSelectionRange(3, 3);
    await disk.hands('slow.log');
    expect(field().selectionStart).toBe(3);

    await enter();
    expect(sent()).toEqual([[PAST, [], 'auto']]);
    expect(attached()).toEqual(['slow.log']);
  });

  it('takes none by Interrupt and send now either', async () => {
    open(WORKING);
    write(MINE);
    await attach('one.log');
    up();
    await userEvent.click(screen.getByRole('button', { name: strings.compose.more }));
    await userEvent.click(screen.getByRole('button', { name: strings.compose.now }));
    expect(sent()).toEqual([[PAST, [], 'interrupt']]);
    expect(field()).toHaveValue(MINE);
    expect(attached()).toEqual(['one.log']);
  });

  it('takes none at all if it is a command', async () => {
    hold([typed(1, '/compact')]);
    open();
    write(MINE);
    await attach('one.log');
    up();
    await attach('new.log');
    await enter();
    expect(onRunCommand).toHaveBeenCalledOnce();
    expect(field()).toHaveValue(MINE);
    expect(attached()).toEqual(['one.log', 'new.log']);
  });

  it('leaves it why one of its files came back', async () => {
    const shot = { name: 'shot.png', mime: 'image/png', size: 3, data_base64: 'AAAA' };
    useDrafts.getState().refuse(KEY, { text: '', attachments: [shot], reason: 'No room' });
    open();
    write(MINE);
    up();
    await enter();
    expect(sent()).toEqual([[PAST, [], 'auto']]);
    expect(attached()).toEqual(['shot.png']);
    expect(screen.getByText('No room')).toBeInTheDocument();
  });
});

describe('a file attached while the draft waits', () => {
  it('goes with what the field holds, which waits for it', async () => {
    open();
    write(MINE);
    await attach('mine.log');
    up();
    pick('new.log');
    expect(attached()).toEqual(['mine.log', 'new.log']);
    expect(round()).toHaveAccessibleName(strings.compose.readingFiles);
    await enter();
    expect(onSend).not.toHaveBeenCalled();

    await disk.hands('new.log');
    await enter();
    expect(sent()).toEqual([[PAST, ['new.log'], 'auto']]);
    expect(field()).toHaveValue(MINE);
    expect(attached()).toEqual(['mine.log']);
  });

  it('goes with an older input as well, if the walk went on to that', async () => {
    open();
    write(MINE);
    await attach('mine.log');
    up();
    await attach('new.log');
    up();
    await enter();
    expect(sent()).toEqual([[OLDEST, ['new.log'], 'auto']]);
    expect(attached()).toEqual(['mine.log']);
  });

  it('goes alone from an emptied field', async () => {
    open();
    write(MINE);
    await attach('mine.log');
    up();
    write('');
    await attach('new.log');
    expect(round()).toBeEnabled();
    await enter();
    expect(sent()).toEqual([['', ['new.log'], 'auto']]);
    expect(field()).toHaveValue(MINE);
    expect(attached()).toEqual(['mine.log']);
  });

  it.each(['Down', 'leaving the conversation'])('is the draft’s where nothing was sent before %s', async (way) => {
    const { unmount } = open();
    write(MINE);
    await attach('mine.log');
    up();
    await attach('new.log');
    if (way === 'Down') {
      down();
    } else {
      unmount();
      open();
    }
    expect(field()).toHaveValue(MINE);
    expect(attached()).toEqual(['mine.log', 'new.log']);

    up();
    await enter();
    expect(sent()).toEqual([[PAST, [], 'auto']]);
    expect(attached()).toEqual(['mine.log', 'new.log']);
  });
});

it('has nothing to send in an emptied field, where only the files of the draft are left', async () => {
  open(WORKING);
  write(MINE);
  await attach('mine.log');
  up();
  write('');
  expect(round()).toHaveAccessibleName(strings.compose.stop);
  await enter();
  expect(onSend).not.toHaveBeenCalled();

  down();
  expect(field()).toHaveValue(MINE);
  expect(attached()).toEqual(['mine.log']);
});

// Nothing waits behind the input then, and they have got the words they were attached for.
it('sends the files of a draft without a word with the input, and says no more why they came back', async () => {
  const shot = { name: 'shot.png', mime: 'image/png', size: 3, data_base64: 'AAAA' };
  useDrafts.getState().refuse(KEY, { text: '', attachments: [shot], reason: 'No room' });
  open();
  expect(screen.getByText('No room')).toBeInTheDocument();
  up();
  await enter();
  expect(sent()).toEqual([[PAST, ['shot.png'], 'auto']]);
  expect(field()).toHaveValue('');
  expect(attached()).toEqual([]);
  expect(screen.queryByText('No room')).toBeNull();
});
