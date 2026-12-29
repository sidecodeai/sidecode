/**
 * What a device sends about a turn the usage limit ended, for the tests of what
 * is drawn of it. None of them names the limit in an error's `code`: a turn's
 * error is its agent's own words, and `limit` is on the end of the turn alone.
 */
import type { LimitStop, ResumeEvent } from '../src/protocol/types';

/** A local afternoon, so that the times read alike in whatever zone the tests run. */
export const at = (hours: number, minutes: number): number => new Date(2026, 8, 17, hours, minutes).getTime();

export const CLAUDE_WORDS = "You've hit your session limit · resets 3:49pm (UTC)";
export const CODEX_WORDS = "You've hit your usage limit. Upgrade to Pro or try again at 3:49 PM.";

export const wentWrong = (message: string, more: Record<string, unknown> = {}): Record<string, unknown> => ({
  kind: 'error',
  message,
  ...more,
});

export const endedAtLimit = (limit: LimitStop = { window_minutes: 300, resets_at: at(15, 49) }): Record<string, unknown> => ({
  kind: 'turn_completed',
  turn_id: 'turn',
  stop_reason: 'error',
  duration_ms: 1200,
  limit,
});

export const resume = (status: ResumeEvent['status'], more: Partial<ResumeEvent> = {}): Record<string, unknown> => ({
  kind: 'resume',
  status,
  ...more,
});

/** The device goes on a minute after the limit resets. */
export const scheduled = (more: Partial<ResumeEvent> = {}): Record<string, unknown> =>
  resume('scheduled', { at: at(15, 50), estimated: false, ...more });
