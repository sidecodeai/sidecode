/**
 * The rows of a transcript on screen: `timelineRows.ts` and `foldRows.ts` fed
 * from the stores, with what each of them remembers from one draw to the next.
 */
import { useMemo, useState } from 'react';
import { useStore } from 'zustand';
import type { TimelineDetail } from '../../protocol/types';
import { useDevices } from '../../stores/devices';
import { useSessions } from '../../stores/sessions';
import type { TimelineState } from '../../stores/timeline';
import { foldRows, type DrawnRow } from './foldRows';
import type { OpenedStore } from './openedSteps';
import { rowBuilder, type Row, type Rows } from './timelineRows';
import { turnSince } from './turnUnderWay';

/** Whether the computer the conversation runs on is online. */
export function useComputerOnline(sessionKey: string): boolean {
  const deviceId = useSessions((s) => s.sessions[sessionKey]?.device_id);
  return useDevices((s) => s.devices.some((device) => device.device_id === deviceId && device.online));
}

/** Every row there is at a level of detail, which one each block is in, and the turn under way. */
export function useRows(
  timeline: TimelineState,
  detail: TimelineDetail,
  sessionKey: string,
  store: OpenedStore,
): Pick<Rows, 'rows' | 'places' | 'turn'> {
  const [build] = useState(rowBuilder);
  const kept = useStore(store, (opened) => opened.kept);
  const online = useComputerOnline(sessionKey);
  const since = useSessions((s) => turnSince(s.sessions[sessionKey], online));
  return build({ timeline, detail, turnSince: since, kept });
}

const NO_CUTS: ReadonlySet<string> = new Set();

/** The rows to draw: at Simple a long run of steps is cut to its end, at Detailed none is. */
export function useFoldedRows(
  rows: readonly Row[],
  detail: TimelineDetail,
  atLatest: boolean,
  store: OpenedStore,
): readonly DrawnRow[] {
  const [cuts, setCuts] = useState(NO_CUTS);
  const steps = useStore(store, (opened) => opened.steps);
  const lists = useStore(store, (opened) => opened.lists);
  const whole = useStore(store, (opened) => opened.runs);
  const opened = useMemo(() => new Set([...steps, ...lists]), [steps, lists]);
  const folded = useMemo(
    () => (detail === 'simple' ? foldRows(rows, { atLatest, cuts, opened, whole }) : { rows, cuts: NO_CUTS }),
    [rows, detail, atLatest, cuts, opened, whole],
  );
  // The cuts just drawn are what the next draw goes by, so they are kept at once.
  if (folded.cuts !== cuts) setCuts(folded.cuts);
  return folded.rows;
}
