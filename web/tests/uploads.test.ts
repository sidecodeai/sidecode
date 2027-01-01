/**
 * A78: files that go to the computer ahead of their message, in pieces, whatever their size. A computer
 * that takes them stands in for the gateway here; what it is told to do, it does once.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { atHand } from '../src/features/chat/attachments';
import { base64ToBytes } from '../src/lib/base64';
import { sendRefusal } from '../src/lib/errors';
import { RequestError } from '../src/lib/ws';
import { useChat } from '../src/stores/chat';
import { useOutbox } from '../src/stores/outbox';
import { signOut } from '../src/stores/signOut';
import { useUploads, type Upload } from '../src/stores/uploads';
import { strings } from '../src/strings';

const link = vi.hoisted(() => ({ rpc: vi.fn() }));

vi.mock('../src/lib/gateway', () => ({
  rpc: link.rpc,
  getSocket: () => null,
  setSocket: () => undefined,
}));

/** The clock of the tests stands still; the line of this computer does not. */
const realTimeout = globalThis.setTimeout;

const KEY = 'dev-1/ses-1';
const KIB = 1024;

interface Piece {
  upload_id: string;
  offset: number;
  size: number;
  data: string;
}

/** A computer: what it holds of each file, and what it does with the next pieces instead of taking them. */
class Computer {
  files = new Map<string, Uint8Array>();
  instead: (() => Promise<unknown> | undefined)[] = [];
  asks = 0;
  largest = 0;
  most = 0;
  private out = 0;
  send = vi.fn(async (_params: unknown): Promise<unknown> => ({ accepted: 'sent' }));
  cancelled: string[] = [];

  answer = async (type: string, params: unknown, options?: { id?: string }): Promise<unknown> => {
    if (type === 'device.upload') return this.take(params as Piece);
    if (type === 'device.upload_cancel') {
      const { upload_id } = params as Piece;
      this.cancelled.push(upload_id);
      this.files.delete(upload_id);
      return {};
    }
    if (type === 'session.send') return this.send({ ...(params as object), id: options?.id });
    throw new Error(`unexpected ${type}`);
  };

  private async take({ upload_id, offset, data }: Piece): Promise<unknown> {
    this.out += 1;
    this.most = Math.max(this.most, this.out);
    try {
      const other = this.instead.shift()?.();
      if (other !== undefined) return await other;
      const bytes = base64ToBytes(data);
      if (bytes.length === 0) this.asks += 1;
      this.largest = Math.max(this.largest, bytes.length);
      const there = this.files.get(upload_id) ?? new Uint8Array();
      if (offset === there.length) {
        const all = new Uint8Array(there.length + bytes.length);
        all.set(there);
        all.set(bytes, there.length);
        this.files.set(upload_id, all);
      }
      const received = this.files.get(upload_id)!.length;
      // Its answer is on its way for a moment, so several pieces can be out.
      await new Promise((resolve) => realTimeout(resolve, 8));
      return { received };
    } finally {
      this.out -= 1;
    }
  }
}

const refusal = (code: string, message = '') => () => Promise.reject(new RequestError({ code, message }));

/** A file with something else at every place, so that one put together wrongly shows. */
function fileOf(size: number, name = 'film.mp4'): File {
  const bytes = new Uint8Array(size);
  for (let i = 0; i < size; i += 1) bytes[i] = (i * 31 + (i >> 8)) & 0xff;
  return new File([bytes], name, { type: 'video/mp4' });
}

/** Compared as a whole: one by one takes seconds for some megabytes. */
const holds = async (film: ReturnType<typeof atHand>): Promise<boolean> =>
  Buffer.from(await film.file.arrayBuffer()).equals(computer.files.get(film.upload_id) ?? new Uint8Array());
const send = (...files: ReturnType<typeof atHand>[]) =>
  useChat.getState().send(KEY, { text: 'cut the first minute', mode: 'auto', attachments: files });
/** Lets every wait of the app pass until this is done. */
async function goesOn(done: Promise<void>): Promise<void> {
  let over = false;
  void done.finally(() => (over = true));
  while (!over) {
    await vi.advanceTimersByTimeAsync(1_000);
    await new Promise((resolve) => realTimeout(resolve, 2));
  }
  await done;
}
const shown = (): Upload | undefined => Object.values(useUploads.getState().uploads)[0];
const outId = (): string => Object.keys(useOutbox.getState().pending)[0]!;

let computer: Computer;
/** What a row was shown of the files on their way. */
let told: Upload[];
let stopTelling: () => void;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  computer = new Computer();
  link.rpc.mockReset();
  link.rpc.mockImplementation(computer.answer);
  told = [];
  stopTelling = useUploads.subscribe(({ uploads }) => told.push(...Object.values(uploads)));
});

afterEach(() => {
  stopTelling();
  signOut();
  vi.useRealTimers();
});

describe('a file of any size', () => {
  it('is on the computer whole before the message that names it goes', async () => {
    const film = atHand(fileOf(5 * KIB * KIB + 17));
    await send(film);

    expect(await holds(film)).toBe(true);
    expect(computer.send).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        session_id: 'ses-1',
        text: 'cut the first minute',
        attachments: [{ name: 'film.mp4', mime: 'video/mp4', upload_id: film.upload_id }],
      }),
    );
    expect(film.upload_id).toMatch(/^[0-9a-f]{32}$/);
    expect(useOutbox.getState().pending).toEqual({});
  });

  it('goes in larger pieces and more of them at once while the answers are quick, never over the bounds', async () => {
    await send(atHand(fileOf(12 * KIB * KIB)));
    expect(computer.largest).toBe(512 * KIB);
    expect(computer.most).toBeGreaterThan(2);
    expect(computer.most).toBeLessThanOrEqual(8);
  });

  it('tells how far it is, over all the files of the message', async () => {
    const size = 700 * KIB;
    await send(atHand(fileOf(size, 'a.mov')), atHand(fileOf(size, 'b.mov')));

    expect(told.every((upload) => upload.size === 2 * size)).toBe(true);
    const received = told.map((upload) => upload.received);
    expect(received).toEqual([...received].sort((a, b) => a - b));
    expect(received.at(0)).toBe(0);
    expect(received.at(-1)).toBe(2 * size);
    expect(shown()).toBeUndefined();
  });

  it('may be empty', async () => {
    const film = atHand(fileOf(0));
    await send(film);
    expect(computer.files.get(film.upload_id)).toHaveLength(0);
    expect(computer.send).toHaveBeenCalledOnce();
  });
});

describe('what passes by itself', () => {
  it.each([
    ['the connection went', refusal('internal')],
    ['there is none', refusal('disconnected')],
    ['the computer is offline', refusal('device_offline')],
    ['no answer came', refusal('timeout')],
  ])('is waited out when %s, and the file goes on from what is there', async (_, fails) => {
    const film = atHand(fileOf(3 * KIB * KIB));
    const taken = () => undefined;
    computer.instead = [taken, taken, fails, fails, fails, fails, fails, fails, fails];
    const sent = send(film);
    await vi.waitFor(() => expect(shown()?.waiting).toBe(true));
    const { received } = shown()!;
    expect(received).toBeGreaterThan(0);

    await goesOn(sent);
    expect(computer.asks).toBeGreaterThan(0);
    expect(await holds(film)).toBe(true);
    expect(computer.send).toHaveBeenCalledOnce();
    // Nothing that had arrived went a second time.
    expect(told.every((upload) => upload.received >= received || told.indexOf(upload) < 4)).toBe(true);
  });

  it('finds a piece that was lost on the way', async () => {
    const film = atHand(fileOf(4 * KIB * KIB));
    const lost = () => Promise.resolve({ received: computer.files.get(film.upload_id)?.length ?? 0 });
    computer.instead = [() => undefined, () => undefined, () => undefined, lost];
    const sent = send(film);
    await goesOn(sent);
    expect(await holds(film)).toBe(true);
  });
});

describe('what ends it', () => {
  it('is a disk without room, and the message comes back with the file’s name', async () => {
    computer.instead = [() => undefined, refusal('too_large', 'only 1.0 GiB is free')];
    const error: unknown = await send(atHand(fileOf(KIB * KIB))).catch((err: unknown) => err);

    expect(sendRefusal(error)).toBe(strings.compose.noRoom('film.mp4'));
    expect(computer.send).not.toHaveBeenCalled();
    expect(useOutbox.getState().pending).toEqual({});
    expect(shown()).toBeUndefined();
  });

  it('is a file that cannot be read any more', async () => {
    const file = fileOf(KIB);
    file.slice = () => ({ arrayBuffer: () => Promise.reject(new Error('gone')) }) as unknown as Blob;
    const error: unknown = await send(atHand(file)).catch((err: unknown) => err);
    expect(sendRefusal(error)).toBe(strings.compose.attachFailed('film.mp4'));
  });

  it('is the person, whose message comes back without a word about it, and the computer lets go of the file', async () => {
    const film = atHand(fileOf(2 * KIB * KIB));
    const never = () => new Promise(() => undefined);
    computer.instead = [() => undefined, never];
    const sent = send(film).catch((err: unknown) => err);
    await vi.waitFor(() => expect(shown()?.received).toBeGreaterThan(0));

    useUploads.getState().cancel(outId());
    expect(sendRefusal(await sent)).toBeNull();
    expect(computer.cancelled).toEqual([film.upload_id]);
    expect(computer.send).not.toHaveBeenCalled();
    expect(useOutbox.getState().pending).toEqual({});

    // The same file sends as well as ever.
    await send(film);
    expect(computer.files.get(film.upload_id)).toHaveLength(2 * KIB * KIB);
    expect(computer.send).toHaveBeenCalledOnce();
  });

  it('is a sign-out, after which nothing goes and nothing comes back', async () => {
    computer.instead = [() => undefined, () => new Promise(() => undefined)];
    const sent = send(atHand(fileOf(2 * KIB * KIB)));
    await vi.waitFor(() => expect(shown()?.received).toBeGreaterThan(0));
    signOut();
    await expect(sent).resolves.toBeUndefined();
    expect(computer.send).not.toHaveBeenCalled();
    expect(computer.cancelled).toEqual([]);
  });
});

describe('a command for the queue', () => {
  const inLine = (text: string, rest: object = {}) =>
    useChat.getState().send(KEY, { text, mode: 'queue', ...rest });
  /** What left for the computer, in order. */
  const left = () => computer.send.mock.calls.map(([params]) => (params as { text: string }).text);
  const row = (text: string) => Object.values(useOutbox.getState().pending).find((send) => send.text === text);
  /** Sends a message whose second piece is not answered before `go` says so. */
  async function onItsWay() {
    let go = (): void => undefined;
    const held = new Promise<undefined>((resolve) => (go = () => resolve(undefined)));
    computer.instead = [() => undefined, () => held.then(() => ({ received: 2 * KIB * KIB }))];
    const sent = send(atHand(fileOf(2 * KIB * KIB))).catch((err: unknown) => err);
    await vi.waitFor(() => expect(shown()?.received).toBeGreaterThan(0));
    return { sent, go };
  }

  it('goes behind the messages above it whose files are still on their way, in the order they were sent', async () => {
    const { sent, go } = await onItsWay();
    const commands = [inLine('/compact'), inLine('/review')];
    await new Promise((resolve) => realTimeout(resolve, 20));
    expect(left()).toEqual([]);
    expect(row('/compact')).toMatchObject({ behind: true, error: null });

    go();
    await goesOn(Promise.all([sent, ...commands]).then(() => undefined));
    expect(left()).toEqual(['cut the first minute', '/compact', '/review']);
    expect(useOutbox.getState().pending).toEqual({});
  });

  it('waits for every one of them, whichever leaves first', async () => {
    for (const id of ['m-1', 'm-2']) {
      const attachments = [atHand(fileOf(KIB))];
      useOutbox.getState().add({
        id,
        sessionKey: KEY,
        sessionId: 'ses-1',
        text: id,
        attachments,
        mode: 'auto',
        at: 1,
        error: null,
      });
    }
    const command = inLine('/compact');
    useOutbox.getState().clear('m-1');
    await new Promise((resolve) => realTimeout(resolve, 20));
    expect(left()).toEqual([]);

    useOutbox.getState().clear('m-2');
    await command;
    expect(left()).toEqual(['/compact']);
  });

  it('goes all the same when the message above comes back', async () => {
    const { sent } = await onItsWay();
    const command = inLine('/compact');
    useUploads.getState().cancel(outId());
    await Promise.all([sent, command]);
    expect(left()).toEqual(['/compact']);
  });

  it('is waited for from when it leaves, and can be sent again then', async () => {
    const { sent, go } = await onItsWay();
    computer.send.mockResolvedValueOnce({ accepted: 'sent' });
    computer.send.mockRejectedValueOnce(new RequestError({ code: 'timeout', message: '' }));
    const command = inLine('/compact');
    const before = row('/compact')!.at;
    vi.spyOn(Date, 'now').mockReturnValue(before + 90_000);
    go();
    await goesOn(Promise.all([sent, command]).then(() => undefined));
    expect(row('/compact')).toMatchObject({ at: before + 90_000, error: '' });
    expect(row('/compact')).not.toHaveProperty('behind');
    vi.restoreAllMocks();
  });

  it('does not go once the person has signed out', async () => {
    const { sent } = await onItsWay();
    const command = inLine('/compact');
    signOut();
    await Promise.all([sent, command]);
    expect(left()).toEqual([]);
    expect(useOutbox.getState().pending).toEqual({});
  });

  it.each([
    { what: 'a message of another conversation', go: () => useChat.getState().send('dev-1/ses-2', { text: 'x', mode: 'queue' }) },
    { what: 'a message that goes at once', go: () => useChat.getState().send(KEY, { text: 'x', mode: 'auto' }) },
    { what: 'what stops the turn', go: () => useChat.getState().send(KEY, { text: 'x', mode: 'interrupt' }) },
    { what: 'an entry that goes back to its place', go: () => inLine('x', { queueTs: 1_000 }) },
  ])('is the only one that waits, not $what', async ({ go }) => {
    await onItsWay();
    await go();
    expect(left()).toEqual(['x']);
  });
});

describe('a message whose files are there', () => {
  it('is sent again without them when nobody can say whether it arrived', async () => {
    computer.send.mockRejectedValueOnce(new RequestError({ code: 'timeout', message: '' }));
    await send(atHand(fileOf(KIB)));
    const pieces = () => link.rpc.mock.calls.filter(([type]) => type === 'device.upload').length;
    const before = pieces();

    const id = outId();
    expect(useOutbox.getState().pending[id]).toMatchObject({ brought: true, error: '' });
    await useChat.getState().retrySend(id).catch(() => undefined);
    // Without a socket a Retry does not leave; the entry is as it was.
    expect(pieces()).toBe(before);
  });

  it('brings one again that the computer has lost, and goes once more under the same id', async () => {
    const film = atHand(fileOf(KIB));
    computer.send.mockImplementationOnce(async () => {
      computer.files.clear();
      throw new RequestError({ code: 'not_found', message: 'a file is not here' });
    });
    await send(film);
    expect(computer.files.get(film.upload_id)).toHaveLength(KIB);
    const [first, second] = computer.send.mock.calls.map(([params]) => params as { id: string });
    expect(second!.id).toBe(first!.id);
  });

  it('is refused at once when it is the session that is gone', async () => {
    computer.send.mockRejectedValue(new RequestError({ code: 'not_found', message: 'no such session' }));
    await expect(send(atHand(fileOf(KIB)))).rejects.toMatchObject({ code: 'not_found' });
    expect(computer.send).toHaveBeenCalledOnce();
  });

  it('comes back after a refusal with files that need not go twice', async () => {
    const film = atHand(fileOf(KIB * KIB));
    computer.send.mockRejectedValueOnce(new RequestError({ code: 'conflict', message: 'busy' }));
    await expect(send(film)).rejects.toMatchObject({ code: 'conflict' });
    link.rpc.mockClear();

    await send(film);
    const pieces = link.rpc.mock.calls.filter(([type]) => type === 'device.upload');
    expect(pieces.map(([, params]) => (params as Piece).data)).toEqual(['']);
  });
});
