/**
 * How the mock device plays its scripted steps, so that a remote turn behaves
 * the same in every session: it stops at its approval and, once that is
 * allowed, at its question, goes on when the person decides or answers, and only
 * its end takes the next queued message. Stop, or a message sent with
 * `mode: "interrupt"`, takes back everything a session's script still has on its
 * way, so nothing of the interrupted turn arrives afterwards, not even next to
 * the new one. Each turn is a run of the script with ids of its own (`turnIds`),
 * so a second turn in a session neither reuses nor reopens the first one's
 * blocks or cards, and only the card the turn waits at moves it on.
 */
import type { Attachment } from '../src/protocol/types';
import { afterAnswer, afterApproval, afterRefusal, turnIds, turnScript, type Step } from './script';

/** What a person says to an agent. A12: `blockId` is the request that carried it. */
export interface Said {
  text: string;
  blockId?: string;
  attachments?: Attachment[];
}

type Stage = 'approval' | 'question';

export interface TurnPlayer {
  /** Play steps against a session, then `done`, all of which Stop can take back. */
  play(sessionId: string, steps: Step[], done?: () => void): void;
  /** Run `run` after `ms` on behalf of a session's script. */
  later(sessionId: string, ms: number, run: () => void): void;
  /** A remote turn from the script, waiting at its approval once that is shown. */
  startTurn(sessionId: string, said: Said): void;
  /**
   * Approval `requestId` was decided: when the turn waits at it, it goes on to its
   * question, or, refused, to its end. False when no scripted turn waits at it.
   */
  decided(sessionId: string, requestId: string, allowed: boolean): boolean;
  /** Question `requestId` was answered, likewise: the turn finishes, then `turnEnded` runs. */
  answered(sessionId: string, requestId: string): boolean;
  /** Stop or an interrupting send: drop what the session's script still has on its way. */
  cancel(sessionId: string): void;
}

/**
 * `perform` emits one step's event; `turnEnded` takes the next queued message
 * once a turn has finished.
 */
export function turnPlayer(
  perform: (sessionId: string, step: Step) => void,
  turnEnded: (sessionId: string) => void,
): TurnPlayer {
  const scheduled = new Map<string, Set<ReturnType<typeof setTimeout>>>();
  /** The run each session's turn belongs to and the card it waits at. */
  const waiting = new Map<string, { run: string; stage: Stage }>();
  let runs = 0;

  const later = (sessionId: string, ms: number, run: () => void): void => {
    const timers = scheduled.get(sessionId) ?? new Set();
    scheduled.set(sessionId, timers);
    const timer = setTimeout(() => {
      timers.delete(timer);
      run();
    }, ms);
    timers.add(timer);
  };

  const play = (sessionId: string, steps: Step[], done?: () => void): void => {
    for (const step of steps) {
      // What comes at once is not put off: from here on the session is in its turn.
      if (step.after === 0) perform(sessionId, step);
      else later(sessionId, step.after, () => perform(sessionId, step));
    }
    const total = steps.at(-1)?.after ?? 0;
    if (done) later(sessionId, total + 20, done);
  };

  const waitAt = (sessionId: string, run: string, stage: Stage) => (): void => {
    waiting.set(sessionId, { run, stage });
  };

  /** Takes the turn from the card it waits at, when that is `requestId`, and says which run it is. */
  const leave = (sessionId: string, stage: Stage, requestId: string): string | null => {
    const at = waiting.get(sessionId);
    if (!at || at.stage !== stage || turnIds(at.run)[stage] !== requestId) return null;
    waiting.delete(sessionId);
    return at.run;
  };

  const finish = (sessionId: string, steps: Step[]): void => {
    play(sessionId, steps, () => turnEnded(sessionId));
  };

  return {
    play,
    later,
    startTurn: (sessionId, said) => {
      runs += 1;
      const run = `live-${runs}`;
      play(sessionId, turnScript(said, run), waitAt(sessionId, run, 'approval'));
    },
    decided: (sessionId, requestId, allowed) => {
      const run = leave(sessionId, 'approval', requestId);
      if (run === null) return false;
      if (allowed) play(sessionId, afterApproval(run), waitAt(sessionId, run, 'question'));
      else finish(sessionId, afterRefusal(run));
      return true;
    },
    answered: (sessionId, requestId) => {
      const run = leave(sessionId, 'question', requestId);
      if (run === null) return false;
      finish(sessionId, afterAnswer(run));
      return true;
    },
    cancel: (sessionId) => {
      for (const timer of scheduled.get(sessionId) ?? []) clearTimeout(timer);
      scheduled.delete(sessionId);
      waiting.delete(sessionId);
    },
  };
}
