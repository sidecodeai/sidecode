import type { ApprovalEvent } from '../../../protocol/types';

/** A plan that would take more lines than this is folded. */
const FOLD_LINES = 14;

/** About how many letters of the card's own size fit its width; a Chinese one is two wide. */
const LINE_WIDTH = 96;

const WIDE = /[\u2E80-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF\uFF00-\uFF60]/g;

/**
 * Whether a plan is long, by its words: the Markdown it is drawn with arrives
 * later than the card, so the page has nothing to measure at first.
 */
export function isLongPlan(plan: string): boolean {
  let lines = 0;
  for (const line of plan.split('\n')) {
    const width = line.length + (line.match(WIDE)?.length ?? 0);
    lines += Math.max(1, Math.ceil(width / LINE_WIDTH));
    if (lines > FOLD_LINES) return true;
  }
  return false;
}

/** What the plan is called, its first line; the device writes "Plan ready: " before it. */
export const planTitle = (event: ApprovalEvent): string =>
  event.title.replace(/^Plan ready(?:: ?|$)/, '');

/** The Markdown a title is parted from the start of its line, as the device does it. */
const LEADING_MARKS = /^[\s#>*\-+`]+/;

/** Whether the plan opens with its own title, which the card then need not say again. */
export function startsWithTitle(plan: string, title: string): boolean {
  const lines = plan.split('\n').map((line) => line.replace(LEADING_MARKS, '').trim());
  return (lines.find((line) => line !== '') ?? '').startsWith(title.trim());
}
