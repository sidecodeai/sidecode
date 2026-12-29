/**
 * What a change made on the model card writes on the session, and what is taken
 * back when the device refuses it. The summary moves on in between, so only what
 * the change itself wrote may go.
 */
import { describe, expect, it } from 'vitest';
import { applyOptions, revertOptions } from '../src/features/chat/sessionOptions';
import type { Session } from '../src/protocol/types';
import { sessions as fixtureSessions } from '../mock/fixtures';

const before: Session = {
  ...fixtureSessions[0]!,
  model: 'opus',
  permission_mode: 'default',
  effort: 'high',
  speed: null,
  activity: { kind: 'think', at: 1_798_000_000_000 },
};

describe('a refused change', () => {
  it('takes back what it wrote and nothing that came after it', () => {
    const patch = { model: 'sonnet', effort: 'low' };
    const now: Session = {
      ...applyOptions(before, patch),
      title: 'Named meanwhile',
      updated_at: before.updated_at + 4,
      activity: { kind: 'step', tool_kind: 'shell', text: 'pytest -x', at: 1_798_000_004_000 },
    };
    expect(revertOptions(now, patch, before)).toEqual({ ...now, model: 'opus', effort: 'high' });
  });

  it('leaves an option that was set again since', () => {
    const patch = { model: 'sonnet', effort: 'low' };
    const now: Session = { ...applyOptions(before, patch), model: 'haiku' };
    expect(revertOptions(now, patch, before)).toEqual({ ...now, effort: 'high' });
  });

  it('leaves the option of another change that is still on its way', () => {
    const patch = { permission_mode: 'plan' };
    const now = applyOptions(applyOptions(before, patch), { speed: 'priority' });
    expect(revertOptions(now, patch, before)).toEqual({ ...before, speed: 'priority' });
  });

  it('goes back from the standard speed, which is null, to the one there was', () => {
    const fast: Session = { ...before, speed: 'priority' };
    const patch = { speed: null };
    expect(revertOptions(applyOptions(fast, patch), patch, fast)).toEqual(fast);
  });
});
