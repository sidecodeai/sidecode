/** A conversation, and what the transcript draws of it, as `rows.json` has them. */
import { createElement } from 'react';
import { LimitRow } from '../../../src/features/chat/blocks/LimitRow';
import { StepLine } from '../../../src/features/chat/blocks/StepLine';
import { stopParts, type LimitRow as Limit } from '../../../src/features/chat/limitStop';
import { endsWithRequest } from '../../../src/features/chat/requestAtEnd';
import { nowWords, stepWords, thingOf, toolKindOf } from '../../../src/features/chat/stepWords';
import { rowBuilder, type Block, type Row, type StepsRow } from '../../../src/features/chat/timelineRows';
import { TurnContext } from '../../../src/features/chat/turnContext';
import { beganAt, isUnderWay, type TurnUnderWay } from '../../../src/features/chat/turnUnderWay';
import { wholeSeconds } from '../../../src/features/chat/useElapsed';
import type { SessionEvent, TimelineDetail } from '../../../src/protocol/types';
import {
  addOptimistic,
  applyEvents,
  emptyTimeline,
  type TimelineItem,
  type TimelineState,
} from '../../../src/stores/timeline';
import { strings } from '../../../src/strings';
import { atTime, lineOf } from '../drawn';
import { numbered, type Event } from '../events';
import { asDrawn, sentence, type Said } from '../sentences';

export interface Conversation {
  readonly name: string;
  readonly events: readonly SessionEvent[];
  readonly sending?: readonly { readonly id: string; readonly text: string }[];
  readonly detail: TimelineDetail;
  readonly turn?: { readonly since?: number };
  readonly opened?: readonly number[];
  readonly now: number;
}

type Circumstances = Partial<Omit<Conversation, 'name' | 'events'>>;

/** A minute after the first event at the latest, where the time makes no difference. */
const SOME_TIME = 60_000;

/** At Simple and with no turn under way, unless it says otherwise. */
export const conversation = (name: string, events: readonly Event[], more: Circumstances = {}): Conversation => ({
  name,
  events: numbered(...events),
  sending: more.sending,
  detail: more.detail ?? 'simple',
  turn: more.turn,
  opened: more.opened,
  now: more.now ?? SOME_TIME,
});

export function rowsDrawn({ events, sending = [], detail, turn: given, opened = [], now }: Conversation): object {
  const timeline = sending.reduce(
    (state, { id, text }) => addOptimistic(state, { id, text, attachments: [], at: now }),
    applyEvents(emptyTimeline(), events),
  );
  const { rows, turn } = rowBuilder()({
    timeline,
    detail,
    turnSince: given ? (given.since ?? Number.POSITIVE_INFINITY) : null,
    kept: new Set(opened.map((seq) => keyAt(timeline, seq))),
  });
  return atTime(now, () => ({
    rows: rows.map((row) => rowOf(row, turn, now)),
    endsWithRequest: endsWithRequest(rows),
  }));
}

/** The key of the block an event with this number made. */
export function keyAt({ order, items }: TimelineState, seq: number): string {
  const key = order.find((one) => items[one]?.seq === seq);
  if (key === undefined) throw new Error(`No block was made by the event ${seq}`);
  return key;
}

const seqOf = ({ seq }: TimelineItem): number => seq;

export function rowOf(row: Row, turn: TurnUnderWay | null, now: number): object {
  if (row.kind === 'steps') return stepsRow(row, turn, now);
  if (row.kind === 'limit') return limitRow(row);
  return row.item.pending ? { kind: 'item', request: row.key } : { kind: 'item', seq: row.item.seq };
}

const limitRow = (row: Limit): object => ({
  kind: 'limit',
  seq: stopParts(row)[0]?.seq,
  errors: row.errors.map(seqOf),
  end: row.end.seq,
  resumes: row.resumes.map(seqOf),
  says: lineOf(createElement(LimitRow, { row })),
});

function stepsRow({ group, steps }: StepsRow, turn: TurnUnderWay | null, now: number): object {
  const [first, ...others] = steps as [Block, ...Block[]];
  const underWay = others.length === 0 && isUnderWay(first.item, turn);
  const line = createElement(StepLine, { group, steps, open: false });
  return {
    kind: 'steps',
    seq: first.item.seq,
    group,
    steps: steps.map(stepOf),
    says: asDrawn(
      sentence(() => (underWay ? doing(first.item, now) : stepWords(group, steps))),
      lineOf(createElement(TurnContext.Provider, { value: turn }, line)),
    ),
    underWay: underWay ? true : undefined,
  };
}

const stepOf = ({ item, inside }: Block): object => ({
  seq: item.seq,
  inside: inside.length === 0 ? undefined : inside.map(stepOf),
});

/** What the agent is at in this step and for how long, from the first second on. */
function doing(item: TimelineItem, now: number): Said {
  const elapsed = now - beganAt(item);
  const extras = elapsed < 1000 ? [] : [{ text: wholeSeconds(elapsed) }];
  if (item.event.kind !== 'tool_call') {
    return { template: strings.steps.thinking, parts: { n: 1, more: 0 }, extras };
  }
  const kind = toolKindOf(item.event);
  const thing = thingOf(kind, item.event);
  const { more = 0 } = thing;
  return { template: nowWords(kind, thing), parts: { a: thing, n: 1 + more, more }, extras };
}
