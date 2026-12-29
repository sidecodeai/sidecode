/**
 * What a row of steps says (`docs/DESIGN.md` § "The timeline"): a sentence of
 * the string tables with the files, commands or tools it is about, and what
 * comes after it, a count or a failure. Only what the device reported is said.
 */
import { andMore, filesNamed } from '../../lib/filesNamed';
import { nowPhrase, stepKind, stepObject, type StepKind } from '../../lib/steps';
import type { ThinkingEvent, ToolCallEvent } from '../../protocol/types';
import type { TimelineItem } from '../../stores/timeline';
import { strings } from '../../strings';
import { commandOf, descriptionOf } from './blocks/stepInput';
import { toolCategory } from './blocks/toolCategory';
import { shortPath } from './shortPath';
import type { Block, StepGroup } from './timelineRows';
import { wholeSeconds } from './useElapsed';

/** One of the things the steps were done to. */
export interface Thing {
  /** As the row calls it: a file's name, a command's first line or what the agent says it is for. */
  readonly name: string;
  /** All of it: the path, the command. */
  readonly whole: string;
  /** The name is a sentence of the agent's, "Run the tests", with a verb of its own. */
  readonly described?: boolean;
  /** How many files there are beside this one, which the device counted and did not name. */
  readonly more?: number;
}

export interface StepWords {
  /** The sentence, with a gap for each of `parts`. */
  readonly template: string;
  readonly parts: { readonly a?: Thing; readonly b?: Thing; readonly n: number; readonly more: number };
  /** What comes after it, each behind a dot of its own. */
  readonly extras: readonly { readonly text: string; readonly bad?: boolean }[];
}

/** A summary is the device's own words, and one too long for the end of a line is cut. */
const LONGEST_SUMMARY = 60;

export function stepWords(group: StepGroup, steps: readonly Block[]): StepWords {
  if (group === 'think') return thoughtWords(steps.map(({ item }) => item));
  const calls = steps.map(({ item }) => item.event as ToolCallEvent);
  const kind = group === 'change' ? mostlyDone(calls) : group;
  const { named: [a, b], n, again } = subjectOf(kind, calls);
  return {
    template: withOneVerb(sentenceFor(kind, n, b), a),
    parts: { a, b, n, more: n - 1 },
    extras: [...(again > 1 ? [{ text: strings.steps.again(again) }] : []), ...outcome(steps, calls)],
  };
}

/** What is being done to a thing right now, with a gap for it: "Running {a}", "Reading {a} and 2 more". */
export const nowWords = (kind: StepKind, { name, described, more = 0 }: Thing): string =>
  described ? `${strings.steps.beforeDescription(name)}{a}` : nowPhrase(kind, andMore('{a}', more));

/** What was done to `n` things, of which a second is named or only counted. */
function sentenceFor(kind: StepKind, n: number, second: Thing | undefined): string {
  const { one, two, many } = strings.steps.done[kind];
  if (n < 2) return one;
  if (n > 2) return many;
  // The other of two commands is counted, and so is a file the device has no name for.
  return second || kind === 'shell' ? two : one.replace('{a}', andMore('{a}', 1));
}

/** Every template begins with its verb. A description has one too, and "Ran Run the tests" has one too many. */
const withOneVerb = (template: string, thing: Thing | undefined): string =>
  thing?.described ? template.slice(template.indexOf('{a}')) : template;

export function toolKindOf(event: ToolCallEvent): StepKind {
  return stepKind(toolCategory(event.tool, event.tool_kind));
}

/* --------------------------------------------------------------- thinking */

/**
 * Thinking says how long it took only when that is known of every part. Not
 * every agent reports it; for one that does not, it is known of the thinking
 * this app watched from its beginning.
 */
function thoughtWords(items: readonly TimelineItem[]): StepWords {
  const times = items.map(thinkingTime);
  const total = times.every((time) => time !== null) ? times.reduce((sum, time) => sum + time, 0) : 0;
  const n = items.length;
  return {
    template: total < 1000 ? strings.steps.thought : strings.steps.thoughtFor(wholeSeconds(total)),
    parts: { n, more: n - 1 },
    extras: n > 1 ? [{ text: strings.steps.parts(n) }] : [],
  };
}

function thinkingTime({ event, began, ts }: TimelineItem): number | null {
  const { done, duration_ms: told } = event as ThinkingEvent;
  if (told !== undefined) return told;
  // One that came whole, in a single event, was not watched.
  return done && began !== undefined && began < ts ? ts - began : null;
}

/* ------------------------------------------------------------- the subject */

/** What the steps were done to: the things to name, how many there are, and how often it was if there is one. */
interface Subject {
  readonly named: readonly Thing[];
  readonly n: number;
  readonly again: number;
}

/** Both verbs are one kind of row, which says the one that was done more. */
function mostlyDone(calls: readonly ToolCallEvent[]): 'edit' | 'write' {
  const written = calls.filter((call) => toolKindOf(call) === 'write').length;
  return written * 2 > calls.length ? 'write' : 'edit';
}

function subjectOf(kind: StepKind, calls: readonly ToolCallEvent[]): Subject {
  switch (kind) {
    case 'todo':
      return { named: [], n: 0, again: 1 };
    case 'read':
    case 'edit':
    case 'write':
      return files(kind, calls);
    case 'shell':
      return commands(calls);
    case 'tool':
      return counted(tools(calls), calls.length);
    default:
      return counted(once(calls.map((call) => thingOf(kind, call))), calls.length);
  }
}

/** What a call was done to: of several files the first, and how many more there are. */
export function thingOf(kind: StepKind, call: ToolCallEvent): Thing {
  if (kind === 'shell') return commandThing(call);
  const { first, more } = filesNamed(kind, call);
  return { name: stepObject(kind, first, toolName(call.tool)), whole: first || call.tool, more };
}

/**
 * A command goes by what the agent says it is for, which is what a person would
 * call it. One that comes without a word on that is read from its beginning on:
 * it may say on its second line what it is, as "cd web && \" and "npm test"
 * under it do.
 */
function commandThing(call: ToolCallEvent): Thing {
  const command = commandOf(call, 'shell') ?? '';
  const whole = command || call.tool;
  const description = descriptionOf(call);
  if (description !== undefined) return { name: description, whole, described: true };
  return { name: stepObject('shell', command, toolName(call.tool)), whole };
}

const once = (things: readonly Thing[]): Thing[] => [
  ...new Map(things.map((thing) => [thing.whole, thing])).values(),
];

/** Two pages of one site are both that site, so it was looked up twice. */
function counted(things: readonly Thing[], times: number): Subject {
  const [first] = things;
  return things.every(({ name }) => name === first?.name)
    ? { named: things.slice(0, 1), n: 1, again: times }
    : { named: things, n: things.length, again: 1 };
}

/**
 * Of several commands the last one is named: it is where the agent got to. One
 * that was run again is counted instead, and so are several the agent described
 * in the same words, for no other command stands behind those.
 */
function commands(calls: readonly ToolCallEvent[]): Subject {
  const all = calls.map((call) => thingOf('shell', call));
  const last = all.at(-1);
  const same = once(all).length === 1 || all.every(({ name, described }) => described && name === last?.name);
  return { named: all.slice(-1), n: same ? 1 : all.length, again: same ? all.length : 1 };
}

/**
 * The files, each once however often it was read, and those behind one title
 * once as well. Two of one name are told apart by their folders.
 */
function files(kind: StepKind, calls: readonly ToolCallEvent[]): Subject {
  const titles = [...new Map(calls.map((call) => [call.title || call.tool, thingOf(kind, call)])).values()];
  const paths = new Set(titles.map(({ whole }) => whole));
  const unnamed = titles.reduce((sum, { more = 0 }) => sum + more, 0);
  const names = [...paths].map((path) => stepObject(kind, path));
  const named = [...paths].slice(0, 2).map((path) => {
    const name = stepObject(kind, path);
    return { name: names.filter((other) => other === name).length > 1 ? shortPath(path, paths) : name, whole: path };
  });
  return { named, n: paths.size + unnamed, again: 1 };
}

/** The tools, each once; one that was only ever used on one thing is called by that. */
function tools(calls: readonly ToolCallEvent[]): Thing[] {
  return [...new Set(calls.map(({ tool }) => tool))].map((tool) => {
    const uses = once(calls.filter((call) => call.tool === tool).map((call) => thingOf('tool', call)));
    const [first] = uses;
    return uses.length === 1 && first ? first : { name: toolName(tool), whole: tool };
  });
}

/** A tool of an MCP server carries the server's name: "mcp__github__get_issue", "github.get_issue". */
const toolName = (tool: string): string =>
  /^mcp__.+?__(.+)$/.exec(tool)?.[1] ?? /^[\w-]+\.([\w-]+)$/.exec(tool)?.[1] ?? tool;

/* ------------------------------------------------------------ the outcome */

function outcome(steps: readonly Block[], calls: readonly ToolCallEvent[]): { text: string; bad?: boolean }[] {
  const out: { text: string; bad?: boolean }[] = [];
  const nested = steps.reduce((sum, step) => sum + stepsInside(step), 0);
  if (nested > 0) out.push({ text: strings.steps.nested(nested) });
  const diffs = calls.flatMap(({ diff }) => (diff ? [diff] : []));
  if (diffs.length > 0) {
    const added = diffs.reduce((sum, diff) => sum + diff.additions, 0);
    const removed = diffs.reduce((sum, diff) => sum + diff.deletions, 0);
    out.push({ text: `+${added} −${removed}` });
  }
  const ending = endingOf(calls, diffs.length > 0);
  return ending ? [...out, ending] : out;
}

/** How it went, when there is something to say: a failure, a stop, or a lone step's summary. */
function endingOf(calls: readonly ToolCallEvent[], hasDiff: boolean): { text: string; bad?: boolean } | null {
  const failed = calls.filter(({ status }) => status === 'failed').length;
  const last = calls.at(-1);
  if (calls.length === 1 && last) return loneEnding(last, hasDiff);
  if (failed > 0) return { text: strings.steps.someFailed(failed), bad: true };
  // A stop is the end of the row: the step it cut short is the last one.
  return last?.status === 'cancelled' ? { text: strings.steps.cancelled } : null;
}

function loneEnding(call: ToolCallEvent, hasDiff: boolean): { text: string; bad?: boolean } | null {
  // Of a change it counts the files, and of a sub-agent it says what was asked for: the row has both.
  const summary = hasDiff || toolKindOf(call) === 'subagent' ? undefined : shortened(call.summary);
  if (call.status === 'failed') return { text: summary ?? strings.steps.failed, bad: true };
  if (call.status === 'cancelled') return { text: strings.steps.cancelled };
  return summary === undefined || /^exit 0$/i.test(summary) ? null : { text: summary };
}

function shortened(summary: string | undefined): string | undefined {
  const line = summary?.split('\n', 1)[0]?.trim();
  if (!line) return undefined;
  return line.length > LONGEST_SUMMARY ? `${line.slice(0, LONGEST_SUMMARY - 1).trimEnd()}…` : line;
}

/** How many steps a sub-agent took, those of its own sub-agents included. */
function stepsInside({ inside }: Block): number {
  return inside.reduce(
    (sum, block) => sum + (isStep(block.item) ? 1 : 0) + stepsInside(block),
    0,
  );
}

const isStep = ({ event }: TimelineItem): boolean => event.kind === 'thinking' || event.kind === 'tool_call';
