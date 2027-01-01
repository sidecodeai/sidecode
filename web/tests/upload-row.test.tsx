/**
 * A78 in a conversation: the message whose files are on their way says how far they are, and can be taken
 * back; and what a composer does with files by whether its computer takes any size.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { UserMessageRow } from '../src/features/chat/blocks/UserMessageRow';
import { MAX_CARRIED, MAX_FILES, isAtHand } from '../src/features/chat/attachments';
import { useAttach } from '../src/features/chat/useAttach';
import type { UserMessageEvent } from '../src/protocol/types';
import { useDrafts } from '../src/stores/drafts';
import { useOutbox } from '../src/stores/outbox';
import { useUploads } from '../src/stores/uploads';
import { strings } from '../src/strings';

const GIB = 1024 ** 3;
const KEY = 'dev-1/ses-1';

const event: UserMessageEvent = {
  seq: 0,
  ts: 1,
  kind: 'user_message',
  block_id: 'req-1',
  text: 'cut the first minute',
  source: 'remote',
  attachments: [{ name: 'film.mp4', mime: 'video/mp4', size: 3 * GIB }],
};

const row = () =>
  render(<UserMessageRow event={event} pending={{ id: 'req-1', text: event.text, attachments: [], at: 1 }} />);

beforeEach(() => {
  useDrafts.getState().reset();
  useOutbox.getState().reset();
  useUploads.getState().reset();
});

afterEach(() => vi.restoreAllMocks());

describe('the row of a message whose files are on their way', () => {
  it('says how far they are in per cent and in bytes, and goes on to say what every message does', () => {
    useUploads.setState({ uploads: { 'req-1': { received: 1.2 * GIB, size: 3 * GIB, waiting: false } } });
    row();
    expect(screen.getByRole('progressbar')).toHaveTextContent('Uploading 40% · 1.2 GiB of 3.0 GiB');
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '40');

    act(() => useUploads.setState({ uploads: {} }));
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(screen.getByText(strings.composer.deliveryUnconfirmed)).toBeInTheDocument();
  });

  it('is never at a hundred before all of it is there', () => {
    useUploads.setState({ uploads: { 'req-1': { received: 3 * GIB - 1, size: 3 * GIB, waiting: false } } });
    row();
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '99');
  });

  it('says that it waits while nothing gets through', () => {
    useUploads.setState({ uploads: { 'req-1': { received: GIB, size: 2 * GIB, waiting: true } } });
    row();
    expect(screen.getByRole('progressbar')).toHaveTextContent(strings.compose.uploadWaiting(50));
  });

  it('takes the message back', async () => {
    const cancel = vi.fn();
    useUploads.setState({ cancel, uploads: { 'req-1': { received: 0, size: 2 * GIB, waiting: false } } });
    row();
    await userEvent.click(screen.getByRole('button', { name: strings.compose.cancelUpload }));
    expect(cancel).toHaveBeenCalledExactlyOnceWith('req-1');
  });
});

describe('the row of a command behind a message whose files are on their way', () => {
  const send = { id: 'req-1', sessionKey: KEY, sessionId: 'ses-1', text: '/compact', attachments: [], mode: 'queue', at: 1, error: null } as const;

  it('says that it is being sent, however long that takes, until it has left', () => {
    useOutbox.setState({ pending: { 'req-1': { ...send, behind: true } } });
    row();
    expect(screen.getByText(strings.chat.sending)).toBeInTheDocument();

    act(() => useOutbox.setState({ pending: { 'req-1': send } }));
    expect(screen.getByText(strings.composer.deliveryUnconfirmed)).toBeInTheDocument();
  });
});

describe('leaving the page while files are on their way', () => {
  const leaves = () => fireEvent(window, new Event('beforeunload', { cancelable: true }));

  it('is asked about, and only then', () => {
    expect(leaves()).toBe(true);
    useUploads.setState({ uploads: { 'req-1': { received: 0, size: 1, waiting: false } } });
    expect(leaves()).toBe(false);
    useUploads.setState({ uploads: {} });
    expect(leaves()).toBe(true);
  });
});

describe('files picked for a computer', () => {
  const files = () => useDrafts.getState().drafts[KEY]?.attachments ?? [];
  const large = (name: string): File => {
    const file = new File(['x'], name);
    Object.defineProperty(file, 'size', { value: 9 * GIB });
    return file;
  };
  const composer = (takesAny: boolean | undefined) => {
    const say = vi.fn();
    const hook = renderHook(({ takes }) => useAttach(KEY, takes, say), { initialProps: { takes: takesAny } });
    return { say, attach: (...picked: File[]) => act(() => hook.result.current(picked)), ...hook };
  };

  it('that takes any size stay where they are, however large', () => {
    const { say, attach } = composer(true);
    const film = large('film.mp4');
    attach(film);
    expect(files()).toEqual([expect.objectContaining({ name: 'film.mp4', size: 9 * GIB, file: film })]);
    expect(say).not.toHaveBeenCalled();
  });

  it('are as many as a message names, and the rest is told of', () => {
    const { say, attach } = composer(true);
    attach(...Array.from({ length: MAX_FILES + 3 }, (_, i) => new File(['x'], `${i}.txt`)));
    expect(files()).toHaveLength(MAX_FILES);
    expect(say).toHaveBeenCalledExactlyOnceWith([strings.compose.attachTooMany(MAX_FILES)]);
  });

  it('with an older client are read, and one too large for a message says what lifts that', async () => {
    const { say, attach } = composer(false);
    attach(large('film.mp4'), new File(['hi'], 'log.txt'));
    expect(say).toHaveBeenCalledExactlyOnceWith([strings.compose.attachTooLarge('film.mp4', '6.0 MiB')]);
    await waitFor(() => expect(files()).toEqual([expect.objectContaining({ data_base64: btoa('hi') })]));
  });

  it('are read after all when the draft moves to an older one, and the larger ones are told of', async () => {
    const { say, attach, rerender } = composer(true);
    const small = Array.from({ length: MAX_CARRIED + 1 }, (_, i) => new File(['hi'], `${i}.txt`));
    attach(large('film.mp4'), ...small);
    expect(files().every(isAtHand)).toBe(true);

    rerender({ takes: undefined });
    expect(files().every(isAtHand)).toBe(true);
    rerender({ takes: false });
    await waitFor(() => expect(files().every((file) => 'data_base64' in file && file.data_base64 === btoa('hi'))).toBe(true));
    expect(files()).toHaveLength(MAX_CARRIED);
    expect(say).toHaveBeenLastCalledWith([
      strings.compose.attachTooLarge('film.mp4', '6.0 MiB'),
      strings.compose.attachTooMany(MAX_CARRIED),
    ]);
  });
});
