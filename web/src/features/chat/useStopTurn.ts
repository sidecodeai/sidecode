import { useCallback, useEffect, useState } from 'react';
import { refusalText } from '../../lib/errors';
import type { Session } from '../../protocol/types';
import { useChat } from '../../stores/chat';
import { strings } from '../../strings';
import { inTurn } from './composerState';

/** How long a stop the device took may leave the turn running before Stop takes another press. */
export const OUTLIVED_MS = 10_000;

/** A turn under way that the session has not named, as while the agent is starting. */
const UNNAMED = '';

interface Asked {
  key: string;
  /** The turn it is to end. */
  turn: string;
  /** The device has taken it. */
  taken: boolean;
}

export interface StopTurn {
  /** From the press until the turn it is to end is over. */
  stopping: boolean;
  stop: () => void;
}

/** Which turn is under way; null at rest, and where nothing is known of it. */
function turnOf(session: Session | undefined, live: boolean): string | null {
  if (!live || !session || !inTurn(session)) return null;
  return session.turn?.turn_id ?? UNNAMED;
}

const isFor = (asked: Asked, key: string, turn: string | null): boolean =>
  asked.key === key && turn !== null && (asked.turn === turn || asked.turn === UNNAMED);

/**
 * Stop, for the conversation on screen. A device answers once it has taken the stop, and the turn
 * ends a moment later, so `stopping` goes on to that end rather than to the answer. A refusal lets
 * go of it at once, and leaving the conversation or losing its computer does for good. A turn that
 * outlives a stop the device took can be stopped again.
 *
 * A42: Stop on a terminal the device types into is an Escape, which the device refuses to type
 * while the CLI has a prompt up. That `conflict` is the device's own sentence: the canned one,
 * about taking the session over, would send the reader the wrong way.
 */
export function useStopTurn(
  key: string,
  session: Session | undefined,
  /** The session's computer is online, and the app is connected to hear from it. */
  live: boolean,
  say: (error: string | null) => void,
): StopTurn {
  const stopTurn = useChat((s) => s.stop);
  const [asked, setAsked] = useState<Asked | null>(null);
  const turn = turnOf(session, live);
  const stopping = asked !== null && isFor(asked, key, turn);
  if (asked !== null && !stopping) setAsked(null);

  const taken = asked?.taken ?? false;
  useEffect(() => {
    if (!taken) return;
    const timer = window.setTimeout(() => setAsked(null), OUTLIVED_MS);
    return () => window.clearTimeout(timer);
  }, [taken]);

  const stop = useCallback(() => {
    const mine: Asked = { key, turn: turn ?? UNNAMED, taken: false };
    /** The answer to a stop that something else has let go of since changes nothing. */
    const answered = (next: Asked | null): void => setAsked((now) => (now === mine ? next : now));
    setAsked(mine);
    say(null);
    stopTurn(key).then(
      () => answered({ ...mine, taken: true }),
      (err: unknown) => {
        answered(null);
        say(refusalText(err, strings.errors.stopFailed));
      },
    );
  }, [stopTurn, key, turn, say]);

  return { stopping, stop };
}
