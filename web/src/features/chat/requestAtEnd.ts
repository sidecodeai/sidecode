/**
 * Whether the last thing the transcript draws is the card of a request that
 * waits for the person. The line at the end would say right under it what the
 * card has just said (`StatusLine.tsx`).
 */
import { createContext, useContext } from 'react';
import type { SessionEvent } from '../../protocol/types';
import type { Block, Row } from './timelineRows';

export const RequestAtEndContext = createContext(false);

export const useRequestAtEnd = (): boolean => useContext(RequestAtEndContext);

export function endsWithRequest(rows: readonly Row[]): boolean {
  const last = rows.at(-1);
  if (last?.kind === 'steps') return isWaiting(lastUnder(last.steps.at(-1)));
  return last?.kind === 'item' && isWaiting(last.item.event);
}

/** Detailed draws a sub-agent's card among its steps, under the one that started it. */
function lastUnder(step: Block | undefined): SessionEvent | undefined {
  const under = step?.inside.at(-1);
  return under === undefined ? step?.item.event : lastUnder(under);
}

const isWaiting = (event: SessionEvent | undefined): boolean =>
  (event?.kind === 'approval' || event?.kind === 'question') && event.status === 'pending';
