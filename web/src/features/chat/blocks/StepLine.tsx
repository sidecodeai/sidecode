import type { ReactNode } from 'react';
import { Extra, HintRow, Obj, phrase } from '../../../components/HintRow';
import type { TimelineItem } from '../../../stores/timeline';
import { strings } from '../../../strings';
import { beganAt, isUnderWay, isUnfinished } from '../turnUnderWay';
import { nowWords, stepWords, thingOf, toolKindOf, type StepWords, type Thing } from '../stepWords';
import type { Block, StepGroup } from '../timelineRows';
import { useTurn } from '../turnContext';
import { useElapsed } from '../useElapsed';
import { StepIcon } from './toolIcons';

interface Props {
  group: StepGroup;
  steps: readonly Block[];
  open: boolean;
  /** Absent when there is nothing under the line. */
  onToggle?: () => void;
}

/** The line a row of steps is drawn as, however many steps it stands for. */
export function StepLine({ group, steps, open, onToggle }: Props) {
  const first = steps[0] as Block;
  return (
    <HintRow icon={<StepIcon event={first.item.event} />} expanded={open} onToggle={onToggle}>
      {steps.length === 1 && isUnfinished(first.item.event) ? (
        <UnfinishedWords group={group} step={first} />
      ) : (
        <Words words={stepWords(group, steps)} />
      )}
    </HintRow>
  );
}

/**
 * A step with no end to it yet. While the agent is at it the line says what it
 * is doing and for how long; a step that was cut short reads as the others do.
 */
function UnfinishedWords({ group, step }: { group: StepGroup; step: Block }) {
  const turn = useTurn();
  if (!isUnderWay(step.item, turn)) return <Words words={stepWords(group, [step])} />;
  return (
    <>
      {doing(step.item)}
      <Elapsed since={beganAt(step.item)} />
    </>
  );
}

function doing({ event }: TimelineItem): ReactNode {
  if (event.kind !== 'tool_call') return strings.steps.thinking;
  const kind = toolKindOf(event);
  const thing = thingOf(kind, event);
  return phrase(nowWords(kind, thing), { a: named(thing) });
}

function Elapsed({ since }: { since: number }) {
  const elapsed = useElapsed(since);
  return elapsed === null ? null : <Extra>{elapsed}</Extra>;
}

function Words({ words: { template, parts, extras } }: { words: StepWords }) {
  return (
    <>
      {phrase(template, { ...parts, a: named(parts.a), b: named(parts.b) })}
      {extras.map(({ text, bad }) => (
        <Extra key={text} bad={bad}>
          {text}
        </Extra>
      ))}
    </>
  );
}

/** The whole of it is one hover away where the name is only its last part, or what the agent calls it. */
function named(thing: Thing | undefined): ReactNode {
  if (!thing) return null;
  const { name, whole, described } = thing;
  const object = <Obj title={whole === name ? undefined : whole}>{name}</Obj>;
  return described ? <span className="step-described">{object}</span> : object;
}
