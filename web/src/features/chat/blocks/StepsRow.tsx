import { useContext } from 'react';
import { mark, OpenedContext, unmark, useOpened } from '../openedSteps';
import type { TimelineHandlers } from '../timelineHandlers';
import type { Block, StepsRow as Row } from '../timelineRows';
import { Step } from './Step';
import { StepLine } from './StepLine';

/**
 * One step, or several of a kind behind one line, which opens to a line for
 * each. A step that was open when others joined it is still open in their list.
 */
export function StepsRow({ row: { group, steps }, handlers }: { row: Row; handlers: TimelineHandlers }) {
  const [only, ...others] = steps;
  if (only && others.length === 0) return <Step block={only} group={group} handlers={handlers} />;
  return <MergedSteps group={group} steps={steps} handlers={handlers} />;
}

function MergedSteps({ group, steps, handlers }: { group: Row['group']; steps: readonly Block[]; handlers: TimelineHandlers }) {
  const store = useContext(OpenedContext);
  const open = useOpened((opened) =>
    steps.some(({ item }) => opened.lists.has(item.key) || opened.steps.has(item.key)),
  );
  const toggle = (): void => {
    const keys = steps.map(({ item }) => item.key);
    if (open) {
      unmark(store, 'lists', keys);
      unmark(store, 'steps', keys);
    } else {
      mark(store, 'lists', keys[0] as string);
    }
  };
  return (
    <div className="step">
      <StepLine group={group} steps={steps} open={open} onToggle={toggle} />
      {open ? (
        <div className="step-list">
          {steps.map((block) => (
            <Step key={block.item.key} block={block} group={group} handlers={handlers} />
          ))}
        </div>
      ) : null}
    </div>
  );
}
