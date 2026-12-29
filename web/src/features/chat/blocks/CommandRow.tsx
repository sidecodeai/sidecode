import { SquareSlash } from 'lucide-react';
import { Extra, HintRow, Obj, phrase } from '../../../components/HintRow';
import { nowPhrase } from '../../../lib/steps';
import type { ToolCallEvent } from '../../../protocol/types';
import type { TimelineItem } from '../../../stores/timeline';
import { strings } from '../../../strings';
import type { TimelineHandlers } from '../timelineHandlers';
import { hasDetails } from './hasDetails';
import { StepDetails } from './StepDetails';
import { useStepOpen } from './useStepOpen';

/**
 * A27: what a slash command answered, which its terminal would have printed.
 * The person asked for it, so it has a row of its own at either level of detail
 * and is never one of the agent's steps.
 */
export function CommandRow({ item, handlers }: { item: TimelineItem; handlers: TimelineHandlers }) {
  const { open, toggle, fetching, fetchWhole } = useStepOpen(item, handlers.onOpenFull);
  const { tool, status, summary } = item.event as ToolCallEvent;
  const command = <Obj>{tool}</Obj>;
  const failed = status === 'failed';
  return (
    <div className="step">
      <HintRow
        icon={<SquareSlash size={16} aria-hidden />}
        expanded={open}
        onToggle={hasDetails(item.event) ? toggle : undefined}
      >
        {status === 'running' ? phrase(nowPhrase('shell', '{a}'), { a: command }) : command}
        {summary || failed ? <Extra bad={failed}>{summary ?? strings.steps.failed}</Extra> : null}
      </HintRow>
      {open ? <StepDetails item={item} fetching={fetching} onFetch={fetchWhole} /> : null}
    </div>
  );
}
