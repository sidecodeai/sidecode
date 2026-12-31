/**
 * What waits stands in one place at a time (`src/stores/chatQueue.ts`). The answer to a message and what
 * the session tells of it come in side by side: the gateway lets the answer through while it holds the
 * session's events back (A56), and an attached session can draw a message before the queue comes without
 * it. The page and the field over it are in `queued-command.test.tsx` and `queued-edit.test.tsx`.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { RequestError } from '../src/lib/ws';
import type { MessageDelivery, QueuedMessage, SessionEvent } from '../src/protocol/types';
import { useChat } from '../src/stores/chat';
import { useOutbox } from '../src/stores/outbox';
import { useSessions } from '../src/stores/sessions';
import { selectView } from '../src/stores/timeline';
import { hold, KEY, replied, session } from './inputHistoryChat';

const { rpc } = vi.hoisted(() => ({ rpc: vi.fn() }));
vi.mock('../src/lib/gateway', () => ({ rpc, getSocket: () => null, setSocket: () => undefined }));

type Input = Parameters<ReturnType<typeof useChat.getState>['send']>[1];

const LINE = '/compact keep the plan';
const FIRST: QueuedMessage = { id: 'q-1', text: 'Then run the full test suite.', ts: 2_000 };
const SECOND: QueuedMessage = { id: 'q-2', text: 'Keep the plan.', ts: 3_000 };
const WAITING = [FIRST, SECOND];

const chat = () => useChat.getState().sessions[KEY]!;
/** How many the summary of the session says wait. */
const counted = () => useSessions.getState().sessions[KEY]!.queued;
const tell = (event: SessionEvent) =>
  useChat.getState().ingestEvent(session.session_id, event, session.device_id);
const queue = (seq: number, pending: QueuedMessage[]): SessionEvent => ({ seq, ts: 1, kind: 'queue', pending });
/** The device's own row of a message. */
const row = (seq: number, id: string, text: string, delivery?: MessageDelivery): SessionEvent => ({
  seq,
  ts: 1,
  kind: 'user_message',
  block_id: id,
  text,
  source: 'remote',
  ...(delivery ? { delivery } : {}),
});
/** Where the line stands, named once for each time it does. */
const places = () => [
  ...selectView(chat().timeline, 'detailed')
    .roots.filter(({ event }) => event.kind === 'user_message' && event.text === LINE)
    .map(() => 'conversation'),
  ...chat()
    .queue.filter(({ text }) => text === LINE)
    .map(() => 'Up next'),
];

/** The conversation, read up to `seq`, with these waiting, of which the device told at `seq` 1. */
function open(waiting: QueuedMessage[], seq = 1): void {
  hold([replied(seq)], { queue: waiting, queueSeq: 1 });
  useSessions.setState({
    sessions: { [KEY]: { ...session, state: 'running', queued: waiting.length } },
    loaded: true,
  });
}
/** Sends the line. The device answers that it waits when the test says so. */
function send(input: Partial<Input> = {}): { id: string; answer: () => Promise<void> } {
  let give: (answer: unknown) => void = () => undefined;
  rpc.mockImplementationOnce(() => new Promise((resolve) => (give = resolve)));
  const over = useChat.getState().send(KEY, { text: LINE, mode: 'auto', ...input });
  const { id } = rpc.mock.calls.at(-1)?.[2] as { id: string };
  return {
    id,
    answer: () => {
      give({ accepted: 'queued', queued_id: id });
      return over;
    },
  };
}

beforeEach(() => {
  rpc.mockReset();
  useOutbox.setState({ pending: {} });
  open(WAITING);
});

/** What the device tells of a message, and where that stands then. */
interface Step {
  news: SessionEvent;
  stands: string[];
}

/** It is held in front of the others, leaves the queue and is drawn, or is drawn and then leaves it. */
function told(id: string, drawn: 'behind' | 'before'): Step[] {
  const waits: Step = { news: queue(2, [{ id, text: LINE, ts: 1_999 }, ...WAITING]), stands: ['Up next'] };
  return drawn === 'before'
    ? [
        waits,
        { news: row(3, id, LINE), stands: ['conversation'] },
        { news: queue(4, WAITING), stands: ['conversation'] },
      ]
    : [
        waits,
        { news: queue(3, WAITING), stands: [] },
        { news: row(4, id, LINE), stands: ['conversation'] },
      ];
}

describe('a message that is answered `queued`', () => {
  const ways = (['behind', 'before'] as const).flatMap((drawn) => [0, 1, 2, 3].map((at) => ({ drawn, at })));

  it.each(ways)('stands in one place, drawn $drawn the queue without it, answered behind $at', async ({ drawn, at }) => {
    const looks = (stands: string[]) => {
      expect(places()).toEqual(stands);
      expect(counted()).toBe(chat().queue.length);
    };
    const take = ({ news, stands }: Step) => {
      tell(news);
      looks(stands);
    };
    const { id, answer } = send({ mode: 'interrupt' });
    looks(['conversation']);
    const steps = told(id, drawn);

    steps.slice(0, at).forEach(take);
    await answer();
    looks(at === 0 ? ['Up next'] : steps[at - 1]!.stands);
    steps.slice(at).forEach(take);

    expect(chat().queue).toEqual(WAITING);
    expect(chat().timeline.optimistic).toEqual([]);
    expect(useOutbox.getState().pending).toEqual({});
  });

  it.each([
    { place: 'in front, where it stops the turn', input: { mode: 'interrupt' }, order: ['new', 'q-1', 'q-2'] },
    { place: 'where it stood, once edited', input: { mode: 'queue', queueTs: 2_500 }, order: ['q-1', 'new', 'q-2'] },
    { place: 'at the end, else', input: { mode: 'auto' }, order: ['q-1', 'q-2', 'new'] },
  ] as const)('waits $place, until the queue comes', async ({ input, order }) => {
    const { id, answer } = send(input);
    await answer();
    expect(chat().queue.map((item) => (item.id === id ? 'new' : item.id))).toEqual(order);
    // An entry that is edited goes back by its `ts`.
    const stamps = chat().queue.map(({ ts }) => ts);
    expect(stamps).toEqual([...new Set(stamps)].sort((a, b) => a - b));
  });

  it('waits at the end on a computer whose clock is ahead, too', async () => {
    open([{ ...FIRST, ts: Date.now() + 60_000 }]);
    const { id, answer } = send();
    await answer();
    expect(chat().queue.map((item) => item.id)).toEqual(['q-1', id]);
  });

  it('waits with the number of its files, if it has any', async () => {
    const file = { name: 'trace.log', mime: 'text/plain', data_base64: 'eA==' };
    await send({ attachments: [file, file] }).answer();
    await send().answer();
    expect(chat().queue.slice(2).map(({ attachments }) => attachments)).toEqual([2, undefined]);
  });

  it.each([
    { which: 'the next', seq: 7 },
    { which: 'one that the cursor has passed', seq: 3 },
  ])('gives way to $which snapshot', async ({ seq }) => {
    open(WAITING, 6);
    await send().answer();
    tell(queue(seq, [SECOND]));
    expect(chat().queue).toEqual([SECOND]);
  });
});

describe('a message that is taken out of the line', () => {
  const takeOut = () => useChat.getState().removeQueued(KEY, FIRST.id);

  it('leaves with the answer, until the queue comes', async () => {
    rpc.mockResolvedValueOnce({});
    await takeOut();
    expect(chat().queue).toEqual([SECOND]);
    expect(counted()).toBe(1);

    // The gateway held this one back from before, and it still replaces what is here.
    tell(queue(2, WAITING));
    expect(chat().queue).toEqual(WAITING);
  });

  it.each(['not_found', 'device_offline'] as const)('stays if that is refused: %s', async (code) => {
    const refusal = new RequestError({ code, message: '' });
    rpc.mockRejectedValueOnce(refusal);
    await expect(takeOut()).rejects.toBe(refusal);
    expect(chat().queue).toEqual(WAITING);
    expect(counted()).toBe(2);

    // Whoever asks again asks the device again.
    rpc.mockResolvedValueOnce({});
    await takeOut();
    expect(chat().queue).toEqual([SECOND]);
  });
});

describe('a message that has its own row', () => {
  it('waits beside that as long as it will be sent again', () => {
    tell(row(2, FIRST.id, FIRST.text, 'absorbed'));
    expect(chat().queue).toEqual(WAITING);
    expect(counted()).toBe(2);

    tell(row(3, FIRST.id, FIRST.text, 'delivered'));
    expect(chat().queue).toEqual([SECOND]);
    expect(counted()).toBe(1);
  });

  it('waits no longer when the row comes late', () => {
    open(WAITING, 6);
    tell(row(4, FIRST.id, FIRST.text));
    expect(chat().timeline.order).toEqual([FIRST.id, 'b6']);
    expect(chat().queue).toEqual([SECOND]);
  });

  it('waits no longer when a page of history has the row', async () => {
    const { id, answer } = send();
    await answer();
    rpc.mockResolvedValueOnce({ events: [row(5, id, LINE)], has_more: false });
    tell(replied(9));
    await vi.waitFor(() => expect(places()).toEqual(['conversation']));
    expect(chat().queue).toEqual(WAITING);
  });
});

it('leaves the count to the device where the queue is not known yet', () => {
  hold([replied(1)]);
  tell(replied(2));
  expect(counted()).toBe(2);
});
