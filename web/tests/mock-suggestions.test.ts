/**
 * A83 — the replies the mock gateway suggests, so `npm run dev:mock` shows one
 * where a gateway would: in "Fix flaky auth test" once its turn has finished, in
 * the account's language, and nowhere else; refused in the gateway's order.
 */
import { describe, expect, it } from 'vitest';
import { afterAnswer, afterRefusal, type Step } from '../mock/script';
import { DEMO_SUGGESTION_SESSION, SUGGESTED, suggestionFor } from '../mock/suggestions';
import type { SessionEvent } from '../src/protocol/types';

const played = (steps: Step[]): SessionEvent[] => steps.map(({ event }, at) => event(at + 1, at + 1));
const finished = played(afterAnswer('run-1'));

const asked = (over: Partial<Parameters<typeof suggestionFor>[0]> = {}) =>
  suggestionFor({
    on: true,
    session: { session_id: DEMO_SUGGESTION_SESSION, state: 'idle', queued: 0 },
    events: finished,
    language: 'en',
    ...over,
  });

const none = (reason: string) => ({ text: null, reason });

describe('the mock’s suggested replies', () => {
  it('answers the finished demo conversation in the account’s language, in one line of at most 100 characters', () => {
    expect(asked()).toEqual({ text: SUGGESTED.en, reason: null });
    expect(asked({ language: 'zh-Hans' })).toEqual({ text: SUGGESTED['zh-Hans'], reason: null });
    for (const text of Object.values(SUGGESTED)) {
      expect(text).toMatch(/^[^/\n][^\n]{0,99}$/);
    }
  });

  it('has nothing plain to say to any other end of a turn, or in another conversation', () => {
    expect(asked({ events: played(afterRefusal('run-1')) })).toEqual(none('none'));
    expect(asked({ session: { session_id: 'ses-push', state: 'idle', queued: 0 } })).toEqual(none('none'));
  });

  it('is not asked for while the conversation does not wait', () => {
    const session = { session_id: DEMO_SUGGESTION_SESSION, queued: 0 };
    expect(asked({ session: { ...session, state: 'running' } })).toEqual(none('not_waiting'));
    expect(asked({ session: { ...session, state: 'idle', queued: 1 } })).toEqual(none('not_waiting'));
    expect(asked({ events: [] })).toEqual(none('not_waiting'));
  });

  it('has none for an account that has not turned them on', () => {
    expect(asked({ on: false })).toEqual(none('off'));
  });
});
