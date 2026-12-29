import type { ToolCallEvent } from '../../protocol/types';
import type { TimelineItem, TimelineState } from '../../stores/timeline';
import { beganAt, isUnderWay, type TurnUnderWay } from './turnUnderWay';

/** What an agent at work is doing, and since when by its device's clock. */
export type Activity =
  | { readonly kind: 'thinking' | 'writing'; readonly since: number }
  | { readonly kind: 'tool'; readonly call: ToolCallEvent; readonly since: number };

/**
 * What the turn under way is at: the newest of its steps that has not ended.
 * Between two steps the agent is thinking about the next one, since the last
 * thing that happened. Null when there is nothing to read it from yet.
 */
export function currentActivity({ order, items }: TimelineState, turn: TurnUnderWay): Activity | null {
  let latest = 0;
  for (let i = order.length - 1; i >= 0; i -= 1) {
    const item = items[order[i] as string];
    // What a sub-agent does is part of the step that started it.
    if (!item || item.parentBlockId !== null) continue;
    if (isUnderWay(item, turn)) return activityOf(item);
    latest = Math.max(latest, item.ts);
  }
  return latest === 0 ? null : { kind: 'thinking', since: latest };
}

function activityOf(item: TimelineItem): Activity {
  const since = beganAt(item);
  if (item.event.kind === 'tool_call') return { kind: 'tool', call: item.event, since };
  return { kind: item.event.kind === 'thinking' ? 'thinking' : 'writing', since };
}
