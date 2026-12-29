import { memo } from 'react';
import { useSettings } from '../../../stores/settings';
import type { TimelineItem } from '../../../stores/timeline';
import type { TimelineHandlers } from '../timelineHandlers';
import { stepGroup, type Block, type StepGroup } from '../timelineRows';
import { useTurn } from '../turnContext';
import { isUnderWay } from '../turnUnderWay';
import { hasDetails } from './hasDetails';
import { ItemView } from './ItemView';
import { OutputBox } from './OutputBox';
import { StepDetails } from './StepDetails';
import { StepLine } from './StepLine';
import { useStepOpen } from './useStepOpen';

interface Props {
  block: Block;
  group: StepGroup;
  handlers: TimelineHandlers;
}

/**
 * One step: its line, what it holds once the reader opens it, and under it what
 * the sub-agent it started did.
 */
export const Step = memo(function Step({ block, group, handlers }: Props) {
  const { item, inside } = block;
  const { open, toggle, fetching, fetchWhole } = useStepOpen(item, handlers.onOpenFull);
  // Detailed draws every step there is, a sub-agent's under the one that started it.
  const chained = useSettings((s) => s.timelineDetail) === 'detailed' || open;
  const opens = inside.length > 0 || hasDetails(item.event);
  return (
    <div className="step">
      <StepLine group={group} steps={[block]} open={open} onToggle={opens ? toggle : undefined} />
      {open ? <StepDetails item={item} fetching={fetching} onFetch={fetchWhole} /> : <LiveOutput item={item} />}
      {chained && inside.length > 0 ? <Chain blocks={inside} handlers={handlers} /> : null}
    </div>
  );
});

/** What the step under way has printed so far, without the reader having to open it. */
function LiveOutput({ item }: { item: TimelineItem }) {
  const { event } = item;
  if (event.kind !== 'tool_call' || event.status !== 'running' || !event.output) return null;
  return <PrintedSoFar item={item} output={event.output} />;
}

function PrintedSoFar({ item, output }: { item: TimelineItem; output: string }) {
  const turn = useTurn();
  if (!isUnderWay(item, turn)) return null;
  return (
    <div className="step-details">
      <OutputBox text={output} live />
    </div>
  );
}

/** A sub-agent's own steps and words, in order. */
function Chain({ blocks, handlers }: { blocks: readonly Block[]; handlers: TimelineHandlers }) {
  return (
    <div className="step-chain">
      {blocks.map((block) => {
        const { item } = block;
        const group = stepGroup(item.event);
        if (group === null) return <ItemView key={item.key} item={item} handlers={handlers} />;
        return <Step key={item.key} block={block} group={group} handlers={handlers} />;
      })}
    </div>
  );
}
