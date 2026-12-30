/** A conversation for the tests of its earlier messages, and the older pages its device has of it. */
import { act } from '@testing-library/react';
import type { ChatSession } from '../src/stores/chat';
import { useChat } from '../src/stores/chat';
import { addOptimistic, applyEvents, emptyTimeline } from '../src/stores/timeline';
import type { Session, SessionEvent } from '../src/protocol/types';

export const session: Session = {
  session_id: 'ses-1',
  device_id: 'dev-1',
  agent: 'claude',
  title: 'Fix flaky auth test',
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'idle',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'claude-sonnet-4-5',
  permission_mode: 'default',
  effort: 'high',
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};
export const KEY = 'dev-1/ses-1';

export const typed = (seq: number, text: string): SessionEvent => ({
  seq,
  ts: seq,
  kind: 'user_message',
  block_id: `m${seq}`,
  text,
  source: 'remote',
});
export const replied = (seq: number): SessionEvent => ({
  seq,
  ts: seq,
  kind: 'assistant_text',
  block_id: `b${seq}`,
  text: 'Done.',
  done: true,
});

/** The conversation is open with these events at hand. */
export function hold(events: SessionEvent[], rest: Partial<ChatSession> = {}): void {
  const chat: ChatSession = {
    key: KEY,
    deviceId: session.device_id,
    sessionId: session.session_id,
    timeline: applyEvents(emptyTimeline(), events),
    todos: [],
    todosSeq: 0,
    queue: [],
    queueSeq: 0,
    usage: null,
    subscription: 'live',
    historyLoading: false,
    historyHasMore: false,
    historyLoaded: true,
    pagesAsked: 1,
    repairing: false,
    generation: 0,
    error: null,
    closedSeq: null,
    ...rest,
  };
  useChat.setState({ sessions: { [KEY]: chat } });
}

/** What is sent from the field is in the transcript before the gateway has answered, as `useChat.send` has it. */
export function sent(text: string): Promise<void> {
  const chat = useChat.getState().sessions[KEY];
  if (!chat) return Promise.reject(new Error('the conversation is not open'));
  const timeline = addOptimistic(chat.timeline, { id: `req-${text}`, text, attachments: [], at: Date.now() });
  useChat.setState({ sessions: { [KEY]: { ...chat, timeline } } });
  return Promise.resolve();
}

/** The answers to the pages that are asked for, each given when the test says so. */
export class Pages {
  private readonly asked: { read: (page: unknown) => void; fail: (why: unknown) => void }[] = [];
  /** How many were asked for so far. */
  count = 0;

  readonly rpc = (type: string): Promise<unknown> => {
    if (type !== 'session.history') return Promise.resolve({});
    this.count += 1;
    return new Promise((read, fail) => this.asked.push({ read, fail }));
  };

  async come(events: SessionEvent[], has_more = false): Promise<void> {
    await act(async () => this.asked.shift()?.read({ events, has_more }));
  }

  async fail(): Promise<void> {
    await act(async () => this.asked.shift()?.fail(new Error('gone')));
  }
}
