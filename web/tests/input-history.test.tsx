/**
 * Up and Down in the composer walk through what was sent (`docs/DESIGN.md` § "The composer"). Which words
 * a step shows and whose key it is are in `fixtures/interface/input-history.json`; this is the field.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, createEvent, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ComponentProps } from 'react';
import { claudeAgent } from '../mock/fixtures';
import type { Command } from '../src/protocol/types';
import { OLDER_PAGES } from '../src/features/chat/olderInputs';
import { SEND_DELAY_MS } from '../src/features/chat/useImeGuard';
import { draftOf, useDrafts } from '../src/stores/drafts';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { hold, KEY, Pages, replied, sent, session, typed } from './inputHistoryChat';
import { pressClock } from './pressClock';

const { rpcMock } = vi.hoisted(() => ({ rpcMock: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({
  rpc: rpcMock,
  getSocket: () => null,
  setSocket: () => undefined,
}));

const { Composer } = await import('../src/features/chat/Composer');

const FIRST = 'fix the flaky test';
const SECOND = 'run it again\nand tell me';
const COMMANDS: Command[] = [
  { name: 'compact', description: 'Make room', argument_hint: null },
  { name: 'cost', description: 'What it cost', argument_hint: null },
] as unknown as Command[];

let clock: ReturnType<typeof pressClock>;
let pages: Pages;
let onSend: ReturnType<typeof vi.fn<(text: string) => Promise<void>>>;
let onRunCommand: ReturnType<typeof vi.fn<(name: string, argument?: string) => Promise<void>>>;

const draft = () => draftOf(KEY)(useDrafts.getState());
const write = (text: string) => fireEvent.change(field(), { target: { value: text } });

function open(props: Partial<ComponentProps<typeof Composer>> = {}) {
  const view = render(
    <Composer
      session={session}
      agent={claudeAgent}
      deviceOnline
      queue={[]}
      question={null}
      sttEnabled={false}
      commands={COMMANDS}
      {...props}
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

/** Presses the key and says whether the field was kept from moving its caret by it. */
function press(key: 'ArrowUp' | 'ArrowDown', held: KeyboardEventInit = {}): boolean {
  const event = createEvent.keyDown(field(), { key, ...held });
  fireEvent(field(), event);
  return event.defaultPrevented;
}
const up = (held?: KeyboardEventInit) => press('ArrowUp', held);
const down = () => press('ArrowDown');

beforeEach(() => {
  clock = pressClock();
  pages = new Pages();
  rpcMock.mockReset();
  rpcMock.mockImplementation(pages.rpc);
  onSend = vi.fn().mockResolvedValue(undefined);
  onRunCommand = vi.fn().mockResolvedValue(undefined);
  hold([typed(1, FIRST), replied(2), typed(3, SECOND), replied(4)]);
});

describe('Up and Down', () => {
  it('walk from the draft to the oldest and back, the caret behind the words each time', () => {
    open();
    write('half a thought');
    for (const words of [SECOND, FIRST]) {
      expect(up()).toBe(true);
      expect(field()).toHaveValue(words);
      expect(field().selectionStart).toBe(words.length);
    }
    expect(up()).toBe(true);
    expect(field()).toHaveValue(FIRST);

    down();
    expect(field()).toHaveValue(SECOND);
    down();
    expect(field()).toHaveValue('half a thought');
    expect(field().selectionStart).toBe('half a thought'.length);
    expect(down()).toBe(false);
  });

  it('are the caret’s inside what was written, with another key and over a selection', () => {
    open();
    write('one\ntwo');
    expect(up()).toBe(false);
    field().setSelectionRange(0, 0);
    expect(up({ shiftKey: true })).toBe(false);
    field().setSelectionRange(0, 2);
    expect(up()).toBe(false);
    expect(field()).toHaveValue('one\ntwo');
    field().setSelectionRange(1, 1);
    expect(up()).toBe(true);
    expect(field()).toHaveValue(SECOND);
  });

  it('are the caret’s where nothing was ever sent', () => {
    hold([replied(1)]);
    open();
    expect(up()).toBe(false);
  });

  it('are the input method’s while it writes', () => {
    open();
    fireEvent.compositionStart(field());
    expect(up()).toBe(false);
    expect(field()).toHaveValue('');
  });

  it('come to what waits in the line first', () => {
    hold([typed(1, FIRST)], { queue: [{ id: 'q1', text: 'then ship it', ts: 5 }] });
    open();
    up();
    expect(field()).toHaveValue('then ship it');
  });

  it('are nobody’s but the caret’s while a queued message is edited', () => {
    useDrafts.getState().beginEdit(KEY, { ts: 7, text: 'then ship it' });
    open();
    expect(up()).toBe(false);
    expect(field()).toHaveValue('then ship it');
  });

  it.each<[string, () => void, string]>([
    ['the draft', () => undefined, 'half a thought'],
    ['the draft with a changed input behind it', () => write('ship it'), 'half a thought\n\nship it'],
  ])('leave %s in a conversation the person goes out of', (_, change, kept) => {
    const { unmount } = open();
    write('half a thought');
    up();
    change();
    unmount();
    expect(draft()).toMatchObject({ text: kept, walk: null });
    open();
    expect(field()).toHaveValue(kept);
  });
});

/** Sends what the field holds, with the moment that Enter waits for an input method. */
const enter = () =>
  act(async () => {
    fireEvent.keyDown(field(), { key: 'Enter' });
    await new Promise((resolve) => setTimeout(resolve, SEND_DELAY_MS + 10));
  });

describe('the list of commands', () => {
  beforeEach(() => hold([typed(1, FIRST), typed(2, '/co')]));

  it('has the keys first while it is open', () => {
    open();
    write('/co');
    expect(screen.getByRole('listbox')).toBeInTheDocument();
    up();
    expect(field()).toHaveValue('/co');
    expect(draft().walk).toBeNull();
  });

  it('stays shut over a command that was sent, until that is changed', () => {
    const onCommandsNeeded = vi.fn();
    open({ onCommandsNeeded });
    up();
    expect(field()).toHaveValue('/co');
    expect(screen.queryByRole('listbox')).toBeNull();
    up();
    expect(field()).toHaveValue(FIRST);
    down();
    expect(onCommandsNeeded).not.toHaveBeenCalled();

    write('/com');
    expect(screen.getByRole('listbox')).toBeInTheDocument();
    expect(onCommandsNeeded).toHaveBeenCalledOnce();
  });

  it('gives no hint for one either', () => {
    hold([typed(1, '/compact')]);
    open();
    up();
    expect(field()).toHaveValue('/compact');
    expect(screen.queryByRole('note')).toBeNull();
    write('/compact ');
    expect(screen.getByRole('note')).toHaveTextContent('Make room');
  });
});

describe('Send', () => {
  it('sends what is shown and brings back the draft, which the same press does not send', async () => {
    open();
    write('half a thought');
    up();
    await enter();
    expect(onSend.mock.calls.map(([text]) => text)).toEqual([SECOND]);
    expect(field()).toHaveValue('half a thought');

    await enter();
    expect(onSend).toHaveBeenCalledOnce();

    clock.later();
    await enter();
    expect(onSend.mock.calls.map(([text]) => text)).toEqual([SECOND, 'half a thought']);
    expect(field()).toHaveValue('');
  });

  it('runs a command that is shown, and brings back the draft', async () => {
    hold([typed(1, '/compact')]);
    open();
    write('half a thought');
    up();
    await enter();
    expect(onRunCommand).toHaveBeenCalledOnce();
    expect(field()).toHaveValue('half a thought');
    await enter();
    expect(onSend).not.toHaveBeenCalled();
  });
});

it('leaves why the draft came back over the field, until its words are changed', async () => {
  useDrafts.getState().refuse(KEY, { text: 'ship it', attachments: [], reason: 'No room' });
  open();
  up();
  expect(field()).toHaveValue(SECOND);
  expect(screen.getByText('No room')).toBeInTheDocument();

  down();
  expect(field()).toHaveValue('ship it');
  expect(screen.getByText('No room')).toBeInTheDocument();

  up();
  await enter();
  expect(onSend).toHaveBeenCalledOnce();
  expect(field()).toHaveValue('ship it');
  expect(screen.getByText('No room')).toBeInTheDocument();

  write('ship');
  expect(screen.queryByText('No room')).toBeNull();
});

it('leaves the field to an Enter that is about to send it', async () => {
  open();
  write('half a thought');
  fireEvent.keyDown(field(), { key: 'Enter' });
  expect(up()).toBe(false);
  await waitFor(() => expect(onSend).toHaveBeenCalledOnce());
  expect(field()).toHaveValue('');
  expect(up()).toBe(true);
});

describe('older pages', () => {
  beforeEach(() => hold([replied(8), typed(9, SECOND)], { historyHasMore: true }));

  it('are read behind the oldest input at hand, and the walk goes on by itself', async () => {
    open();
    up();
    expect(pages.count).toBe(0);
    expect(up()).toBe(true);
    expect(pages.count).toBe(1);
    expect(field()).toHaveValue(SECOND);

    await pages.come([typed(1, FIRST), replied(2)]);
    expect(field()).toHaveValue(FIRST);
    expect(field().selectionStart).toBe(FIRST.length);
  });

  it('are ten at the most for one press, and one search at a time', async () => {
    hold([replied(98), typed(99, SECOND)], { historyHasMore: true });
    open();
    up();
    up();
    up();
    for (let read = 1; read <= OLDER_PAGES; read += 1) {
      expect(pages.count).toBe(read);
      await pages.come([replied(98 - read)], true);
    }
    expect(pages.count).toBe(10);
    expect(field()).toHaveValue(SECOND);

    up();
    expect(pages.count).toBe(11);
  });

  it('hold Send for a moment once they bring an input, which nobody has read yet', async () => {
    open();
    up();
    up();
    await pages.come([typed(1, FIRST)]);
    await enter();
    expect(onSend).not.toHaveBeenCalled();

    clock.later();
    await enter();
    expect(onSend.mock.calls.map(([text]) => text)).toEqual([FIRST]);
  });

  it('change nothing under an input method', async () => {
    open();
    up();
    up();
    fireEvent.compositionStart(field());
    await pages.come([typed(1, FIRST)]);
    expect(field()).toHaveValue(SECOND);
  });

  it('change nothing under an Enter that is about to send the field', async () => {
    open();
    write('half a thought');
    up();
    up();
    fireEvent.keyDown(field(), { key: 'Enter' });
    await pages.come([typed(1, FIRST)]);
    expect(field()).toHaveValue(SECOND);
    await waitFor(() => expect(onSend).toHaveBeenCalledOnce());
    expect(onSend.mock.calls[0]?.[0]).toBe(SECOND);
    expect(field()).toHaveValue('half a thought');
  });

  it('are read also where no input is at hand yet', async () => {
    hold([replied(8)], { historyHasMore: true });
    open();
    write('half a thought');
    expect(up()).toBe(true);
    await pages.come([typed(1, FIRST)]);
    expect(field()).toHaveValue(FIRST);
    down();
    expect(field()).toHaveValue('half a thought');
  });

  it.each<[string, () => unknown, string]>([
    ['wrote on', () => write('something else'), 'something else'],
    ['walked back', down, 'half a thought'],
  ])('change nothing for somebody who %s meanwhile', async (_, does, words) => {
    open();
    write('half a thought');
    up();
    up();
    does();
    await pages.come([typed(1, FIRST)]);
    expect(field()).toHaveValue(words);
  });

  describe('that are asked for from the empty field', () => {
    beforeEach(() => {
      hold([replied(8)], { historyHasMore: true });
      onSend.mockImplementation(sent);
      open();
      up();
    });

    it('bring their input', async () => {
      await pages.come([typed(1, FIRST)]);
      expect(field()).toHaveValue(FIRST);
    });

    it('do not bring back a message that was sent meanwhile, nor anything older', async () => {
      write('ship it');
      await enter();
      expect(field()).toHaveValue('');
      await pages.come([typed(1, FIRST)], true);
      expect(field()).toHaveValue('');
      expect(pages.count).toBe(1);

      clock.later();
      await enter();
      expect(onSend).toHaveBeenCalledOnce();
      expect(up()).toBe(true);
      expect(field()).toHaveValue('ship it');
    });

    it('change nothing behind files that were sent without a word', async () => {
      const file = { name: 'shot.png', mime: 'image/png', size: 3, data_base64: 'AAAA' };
      act(() => void useDrafts.getState().addAttachments(KEY, [file]));
      await enter();
      expect(onSend).toHaveBeenCalledOnce();
      await pages.come([typed(1, FIRST)]);
      expect(field()).toHaveValue('');
    });

    it('change nothing for somebody who wrote and took it out again, until Up is pressed once more', async () => {
      write('s');
      write('');
      await pages.come([typed(1, FIRST)]);
      expect(field()).toHaveValue('');
      up();
      expect(field()).toHaveValue(FIRST);
    });

    it('serve another Up that comes while the page is on its way', async () => {
      write('s');
      write('');
      up();
      expect(pages.count).toBe(1);
      await pages.come([typed(1, FIRST)]);
      expect(field()).toHaveValue(FIRST);
    });
  });

  it('change nothing where the conversation was left', async () => {
    const { unmount } = open();
    up();
    up();
    unmount();
    await pages.come([typed(1, FIRST)]);
    expect(draft().text).toBe('');
  });

  it('leave the field as it is when they cannot be read, and can be asked for again', async () => {
    open();
    up();
    up();
    await pages.fail();
    expect(field()).toHaveValue(SECOND);
    up();
    await pages.come([typed(1, FIRST)]);
    expect(field()).toHaveValue(FIRST);
  });
});

it('leaves the plus as it is for somebody with a mouse', async () => {
  open();
  await userEvent.click(screen.getByRole('button', { name: strings.compose.attach }));
  expect(screen.queryByText(strings.compose.earlier)).toBeNull();
});
