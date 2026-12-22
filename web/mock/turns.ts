/**
 * How the mock device plays its scripted steps, so that a remote turn behaves
 * the same in every session: it stops at its approval and then at its
 * question, goes on when the person decides or answers, and only its end takes
 * the next queued message. Stop, or a message sent with `mode: "interrupt"`,
 * takes back everything a session's script still has on its way, so nothing of
 * the interrupted turn arrives afterwards, not even next to the new one. Each
 * turn is a run of the script with ids of its own (`turnIds`), so a second turn
 * in a session neither reuses nor reopens the first one's blocks or cards, and
 * only the card the turn waits at moves it on.
 */
import { afterAnswer, afterApproval, turnIds, turnScript, type Step } from './script';

export interface TurnPlayer {
  /** Play steps against a session, then `done`, all of which Stop can take back. */
  play(sessionId: string, steps: Step[], done?: () => void): void;
  /** Run `run` after `ms` on behalf of a session's script. */
  later(sessionId: string, ms: number, run: () => void): void;
  /** A remote turn from the script, waiting at its approval once that is shown. */
  startTurn(sessionId: string, text: string, blockId?: string): void;
  /** Approval `requestId` was decided: when the turn waits at it, it runs on to its question. */
  approved(sessionId: string, requestId: string): void;
  /** Question `requestId` was answered: when the turn waits at it, it finishes, then `turnEnded` runs. */
  answered(sessionId: string, requestId: string): void;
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
  const waiting = new Map<string, { run: string; stage: 'approval' | 'question' }>();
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
    for (const step of steps) later(sessionId, step.after, () => perform(sessionId, step));
    const total = steps.at(-1)?.after ?? 0;
    if (done) later(sessionId, total + 20, done);
  };

  /** Moves the turn on when it waits at `stage` for `requestId`, and only then. */
  const resume = (
    sessionId: string,
    stage: 'approval' | 'question',
    requestId: string,
    next: (run: string) => { steps: Step[]; done: () => void },
  ) => {
    const at = waiting.get(sessionId);
    if (!at || at.stage !== stage || turnIds(at.run)[stage] !== requestId) return;
    waiting.delete(sessionId);
    const { steps, done } = next(at.run);
    play(sessionId, steps, done);
  };

  return {
    play,
    later,
    startTurn: (sessionId, text, blockId) => {
      runs += 1;
      const run = `live-${runs}`;
      play(sessionId, turnScript(text, run, blockId), () => waiting.set(sessionId, { run, stage: 'approval' }));
    },
    approved: (sessionId, requestId) =>
      resume(sessionId, 'approval', requestId, (run) => ({
        steps: afterApproval(run),
        done: () => waiting.set(sessionId, { run, stage: 'question' }),
      })),
    answered: (sessionId, requestId) =>
      resume(sessionId, 'question', requestId, (run) => ({
        steps: afterAnswer(run),
        done: () => turnEnded(sessionId),
      })),
    cancel: (sessionId) => {
      for (const timer of scheduled.get(sessionId) ?? []) clearTimeout(timer);
      scheduled.delete(sessionId);
      waiting.delete(sessionId);
    },
  };
}
