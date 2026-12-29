/**
 * What the transcript draws, row by row (`docs/DESIGN.md` § "The timeline"): a
 * message, a card or a notice is a row, and so is a step an agent took. At
 * Simple the steps of one kind that follow one another share a row, and so does
 * all that is said of a stop at the usage limit (`limitStop.ts`).
 *
 * A reply arrives in hundreds of small updates, each to a block that is drawn
 * already. Such an update makes one new row; every other row stays the object
 * it was, so nothing else is drawn again.
 */
import { stepKind, type StepKind } from '../../lib/steps';
import type { SessionEvent, TimelineDetail } from '../../protocol/types';
import {
  isCommandOutput,
  isDrawnAt,
  selectView,
  type TimelineItem,
  type TimelineState,
  type TimelineView,
} from '../../stores/timeline';
import { toolCategory } from './blocks/toolCategory';
import { isOfStop, stopParts, withLimitStops, type LimitRow } from './limitStop';
import { isUnderWay, turnUnderWay, type TurnUnderWay } from './turnUnderWay';

/** What a line of steps is about. Writing a file changes it, as an edit does. */
export type StepGroup = 'think' | 'change' | Exclude<StepKind, 'edit' | 'write'>;

/** A block, and what the sub-agent it started did, in order. */
export interface Block {
  readonly item: TimelineItem;
  readonly inside: readonly Block[];
}

export interface ItemRow {
  readonly kind: 'item';
  readonly key: string;
  readonly item: TimelineItem;
}

export interface StepsRow {
  readonly kind: 'steps';
  /** The first step's, so that the row keeps it as more steps join. */
  readonly key: string;
  readonly group: StepGroup;
  /** One or more. */
  readonly steps: readonly Block[];
}

type PlainRow = ItemRow | StepsRow;

export type Row = PlainRow | LimitRow;

export interface RowsInput {
  readonly timeline: TimelineState;
  readonly detail: TimelineDetail;
  /** When the turn under way began, or null while none is (`turnUnderWay.ts`). */
  readonly turnSince: number | null;
  /** Steps the reader opened at any time: each stays where it is while it runs. */
  readonly kept: ReadonlySet<string>;
}

export interface Rows {
  readonly input: RowsInput;
  readonly turn: TurnUnderWay | null;
  readonly rows: readonly Row[];
  /**
   * The index of the row each drawn block is in. It is the same map for as long
   * as every block keeps its place, whatever changes inside the blocks.
   */
  readonly places: ReadonlyMap<string, number>;
}

const NOTHING_INSIDE: readonly Block[] = [];

/** What kind of step the block is, or null for one that is no step at all. */
export function stepGroup(event: SessionEvent): StepGroup | null {
  if (event.kind === 'thinking') return 'think';
  if (event.kind !== 'tool_call' || isCommandOutput(event)) return null;
  const kind = stepKind(toolCategory(event.tool, event.tool_kind));
  return kind === 'edit' || kind === 'write' ? 'change' : kind;
}

/** A reply before its first word. */
const isBlank = (event: SessionEvent): boolean => event.kind === 'assistant_text' && !event.text;

/**
 * Whether the line at the end of the transcript stands for this step for now.
 * Simple says what an agent is doing there alone, and gives the step a row once
 * it is done; one the reader opened stays where it is.
 */
const isToldBelow = (item: TimelineItem, { detail, kept }: RowsInput, turn: TurnUnderWay | null): boolean =>
  detail === 'simple' && isUnderWay(item, turn) && !kept.has(item.key);

/**
 * Rows for one timeline after another, each time reusing what has not changed.
 * What it remembers only saves work: the same input gives equal rows whatever
 * came before it.
 */
export function rowBuilder(): (input: RowsInput) => Rows {
  let last: Rows | null = null;
  return (input) => {
    last = (last && patched(last, input)) ?? rebuilt(input, last);
    return last;
  };
}

/* ------------------------------------------------------------- from scratch */

function rebuilt(input: RowsInput, previous: Rows | null): Rows {
  const turn = turnUnderWay(input.timeline, input.turnSince);
  const view = selectView(input.timeline, input.detail);
  const fresh = input.detail === 'simple' ? withLimitStops(merged(view, input, turn)) : separate(view);
  const rows = fresh.map((row) => reused(row, previous));
  const places = new Map<string, number>();
  rows.forEach((row, index) => {
    if (row.kind === 'steps') place(row.steps, index, places);
    else if (row.kind === 'limit') stopParts(row).forEach(({ key }) => places.set(key, index));
    else places.set(row.key, index);
  });
  return { input, turn, rows, places };
}

function place(blocks: readonly Block[], index: number, places: Map<string, number>): void {
  for (const { item, inside } of blocks) {
    places.set(item.key, index);
    place(inside, index, places);
  }
}

/** A row for every block, steps included. */
function separate(view: TimelineView): PlainRow[] {
  return view.roots.filter((item) => !isBlank(item.event)).map((item) => rowOf(item, view));
}

function rowOf(item: TimelineItem, view: TimelineView): PlainRow {
  const group = stepGroup(item.event);
  if (group === null) return { kind: 'item', key: item.key, item };
  return { kind: 'steps', key: item.key, group, steps: [blockOf(item, view)] };
}

function blockOf(item: TimelineItem, view: TimelineView): Block {
  const held = view.children[item.key];
  if (held === undefined) return { item, inside: NOTHING_INSIDE };
  const drawn = held.filter((child) => !isBlank(child.event));
  return { item, inside: drawn.map((child) => blockOf(child, view)) };
}

/**
 * Steps of one kind in one row, for as long as nothing else is drawn between
 * them. A step told at the end of the transcript has no row yet, but it parts
 * the steps around it if it is of another kind: it will stand between them, and
 * a row that was drawn is never torn in two.
 */
function merged(view: TimelineView, input: RowsInput, turn: TurnUnderWay | null): PlainRow[] {
  const rows: PlainRow[] = [];
  // What the last block was, if it was a step, and the row its kind is in.
  let group: StepGroup | null = null;
  let steps: Block[] | null = null;
  for (const item of view.roots) {
    if (isBlank(item.event)) continue;
    const row = rowOf(item, view);
    const before: StepGroup | null = group;
    group = row.kind === 'steps' ? row.group : null;
    if (group === null || group !== before) steps = null;
    if (row.kind === 'item') {
      rows.push(row);
    } else if (isToldBelow(item, input, turn)) {
      continue;
    } else if (steps === null) {
      steps = [...row.steps];
      rows.push({ ...row, steps });
    } else {
      steps.push(...row.steps);
    }
  }
  return rows;
}

/* ------------------------------------------------------- what did not change */

/** The row as the object it was, or with the blocks it was made of. */
function reused(row: Row, previous: Rows | null): Row {
  const index = previous?.places.get(row.key);
  const was = index === undefined ? undefined : previous?.rows[index];
  if (was === undefined || was.key !== row.key) return row;
  if (row.kind === 'item') return was.kind === 'item' && was.item === row.item ? was : row;
  if (row.kind === 'limit') return was.kind === 'limit' && sameItems(stopParts(row), stopParts(was)) ? was : row;
  if (was.kind !== 'steps') return row;
  const steps = reusedBlocks(row.steps, was.steps);
  return steps === was.steps && was.group === row.group ? was : { ...row, steps };
}

const sameItems = (items: readonly TimelineItem[], were: readonly TimelineItem[]): boolean =>
  items.length === were.length && items.every((item, index) => item === were[index]);

function reusedBlocks(blocks: readonly Block[], were: readonly Block[]): readonly Block[] {
  const next = blocks.map((block, index) => {
    const here = were[index];
    const was = here?.item.key === block.item.key ? here : were.find(({ item }) => item.key === block.item.key);
    if (was === undefined) return block;
    const inside = reusedBlocks(block.inside, was.inside);
    return was.item === block.item && was.inside === inside ? was : { ...block, inside };
  });
  return next.length === were.length && next.every((block, index) => block === were[index]) ? were : next;
}

/* -------------------------------------------------- a change inside the rows */

/**
 * The rows with only the changed blocks replaced, or null when a block may have
 * come, gone or moved. Streaming never moves one: `order` is the same array.
 */
function patched(previous: Rows, input: RowsInput): Rows | null {
  const before = previous.input;
  const { order, items, optimistic } = input.timeline;
  if (
    order !== before.timeline.order ||
    optimistic !== before.timeline.optimistic ||
    input.detail !== before.detail ||
    input.turnSince !== before.turnSince ||
    input.kept !== before.kept
  ) {
    return null;
  }
  if (items === before.timeline.items) return { ...previous, input };
  let rows: Row[] | null = null;
  for (const key of order) {
    const item = items[key];
    const was = before.timeline.items[key];
    if (item === was) continue;
    if (!item || !was || !keepsPlace(item, was, previous)) return null;
    const index = previous.places.get(key);
    // A step told below, or another agent's message: its row is still to come.
    if (index === undefined) continue;
    rows ??= [...previous.rows];
    // What a stop at the limit is told by keeps no place, so this is no row of one.
    rows[index] = replaced(rows[index] as PlainRow, item, items);
  }
  return { ...previous, input, rows: rows ?? previous.rows };
}

/** Whether nothing the rows are laid out by has changed about the block. */
function keepsPlace(item: TimelineItem, was: TimelineItem, { input, turn }: Rows): boolean {
  return (
    !isOfStop(item.event) &&
    !isOfStop(was.event) &&
    item.parentBlockId === was.parentBlockId &&
    stepGroup(item.event) === stepGroup(was.event) &&
    isBlank(item.event) === isBlank(was.event) &&
    isDrawnAt(item, input.detail) === isDrawnAt(was, input.detail) &&
    isToldBelow(item, input, turn) === isToldBelow(was, input, turn)
  );
}

function replaced(row: PlainRow, item: TimelineItem, items: TimelineState['items']): Row {
  if (row.kind === 'item') return { ...row, item };
  // From the row's own step down to the block, which is that step or lies under it.
  const path = [item.key];
  let at: TimelineItem | undefined = item;
  while (at && !row.steps.some((step) => step.item.key === path[0])) {
    at = items[at.parentBlockId ?? ''];
    if (at) path.unshift(at.key);
  }
  return { ...row, steps: withBlock(row.steps, path, item) };
}

function withBlock(blocks: readonly Block[], path: readonly string[], item: TimelineItem): readonly Block[] {
  const [key, ...deeper] = path;
  return blocks.map((block) => {
    if (block.item.key !== key) return block;
    return deeper.length === 0 ? { ...block, item } : { ...block, inside: withBlock(block.inside, deeper, item) };
  });
}
