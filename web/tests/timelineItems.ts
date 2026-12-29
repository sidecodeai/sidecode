/** Blocks of a conversation as the timeline holds them, for the tests of what is drawn of them. */
import type { StepsRow } from '../src/features/chat/timelineRows';
import { stepGroup } from '../src/features/chat/timelineRows';
import type { SessionEvent, ToolCallEvent } from '../src/protocol/types';
import { applyEvents, emptyTimeline, type TimelineItem, type TimelineState } from '../src/stores/timeline';

/** Events as they arrive, numbered from 1 a second apart unless they say otherwise. */
export function numbered(...events: Record<string, unknown>[]): SessionEvent[] {
  return events.map((event, index) => ({ seq: index + 1, ts: (index + 1) * 1000, ...event }) as unknown as SessionEvent);
}

export const timelineOf = (...events: Record<string, unknown>[]): TimelineState =>
  applyEvents(emptyTimeline(), numbered(...events));

/** A finished tool call, of the kind and with the title given. */
export const tool = (id: string, kind: string, title: string, more: Partial<ToolCallEvent> = {}): Record<string, unknown> => ({
  kind: 'tool_call',
  block_id: id,
  tool: TOOLS[kind] ?? kind,
  tool_kind: kind,
  title,
  status: 'succeeded',
  started_at: 1000,
  ...more,
});

const TOOLS: Record<string, string> = {
  shell: 'Bash',
  read: 'Read',
  edit: 'Edit',
  write: 'Write',
  search: 'Grep',
  web: 'WebFetch',
  subagent: 'Task',
  todo: 'TodoWrite',
};

export const thought = (id: string, more: Record<string, unknown> = {}): Record<string, unknown> => ({
  kind: 'thinking',
  block_id: id,
  text: `thoughts of ${id}`,
  done: true,
  ...more,
});

export const said = (id: string, text = `words of ${id}`, more: Record<string, unknown> = {}): Record<string, unknown> => ({
  kind: 'assistant_text',
  block_id: id,
  text,
  done: true,
  ...more,
});

export const asked = (id: string, text = `asking ${id}`, more: Record<string, unknown> = {}): Record<string, unknown> => ({
  kind: 'user_message',
  block_id: id,
  source: 'remote',
  text,
  ...more,
});

/** One block as the timeline holds it. */
export function itemOf(event: SessionEvent): TimelineItem {
  const state = applyEvents(emptyTimeline(), [event]);
  return state.items[state.order[0] as string] as TimelineItem;
}

/** A row of the one step. */
export const stepsRow = (item: TimelineItem): StepsRow => ({
  kind: 'steps',
  key: item.key,
  group: stepGroup(item.event) ?? 'tool',
  steps: [{ item, inside: [] }],
});
