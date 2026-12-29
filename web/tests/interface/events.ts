/** Events of the protocol that have what a question turns on, and no more. */
export { asked, numbered, said, thought } from '../timelineItems';

export type Event = Record<string, unknown>;

const TOOLS: Readonly<Record<string, string>> = {
  shell: 'Bash',
  read: 'Read',
  edit: 'Edit',
  write: 'Write',
  search: 'Grep',
  web: 'WebFetch',
  subagent: 'Task',
  todo: 'TodoWrite',
};

/** A tool call that has ended, unless `more` says otherwise. */
export const tool = (id: string, kind: string, title: string, more: Event = {}): Event => ({
  kind: 'tool_call',
  block_id: id,
  tool: TOOLS[kind] ?? kind,
  tool_kind: kind,
  title,
  status: 'succeeded',
  ...more,
});

/** A call that has not ended, since `startedAt` by the device's clock. */
export const running = (startedAt: number): Event => ({ status: 'running', started_at: startedAt });

/** What a sub-agent did, under the call that started it. */
export const under = (parent: string, event: Event): Event => ({ ...event, parent_block_id: parent });

export const approval = (id: string, more: Event = {}): Event => ({
  kind: 'approval',
  block_id: id,
  request_id: 'q',
  tool: 'Bash',
  tool_kind: 'shell',
  title: 'npm ci',
  status: 'pending',
  options: [],
  ...more,
});

export const question = (id: string, more: Event = {}): Event => ({
  kind: 'question',
  block_id: id,
  request_id: 'q',
  status: 'pending',
  questions: [],
  ...more,
});

/** What a device newer than the app may send: an event of a kind the protocol does not have. */
export const unheardOf = (id: string, more: Event = {}): Event => ({
  kind: 'postcard',
  block_id: id,
  text: 'Greetings',
  ...more,
});

export const turnEnded = (reason: string): Event => ({
  kind: 'turn_completed',
  turn_id: 't',
  stop_reason: reason,
  duration_ms: 1,
});
