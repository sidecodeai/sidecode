import type { SessionEvent } from '../../../protocol/types';
import { isCut } from './toolCut';

/** Whether a step has anything to open: a brief page's cut parts are something too (A60). */
export function hasDetails(event: SessionEvent): boolean {
  if (event.kind === 'thinking') return Boolean(event.text);
  if (event.kind !== 'tool_call') return false;
  return event.input !== undefined || event.output !== undefined || event.diff?.patch !== undefined || isCut(event);
}
