import { describe, expect, it } from 'vitest';
import { sessionRing } from '../src/components/sessionRing';
import type { SessionActivity, SessionState } from '../src/protocol/types';

const activity = (kind: SessionActivity['kind']): SessionActivity => ({ kind, at: 0 });

describe('the ring around an agent', () => {
  it('follows what the session is doing', () => {
    expect(sessionRing({ state: 'starting' }, true)).toBe('working');
    expect(sessionRing({ state: 'running' }, true)).toBe('working');
    expect(sessionRing({ state: 'needs_approval' }, true)).toBe('waiting');
    expect(sessionRing({ state: 'needs_input' }, true)).toBe('waiting');
    expect(sessionRing({ state: 'error' }, true)).toBe('failed');
    expect(sessionRing({ state: 'idle' }, true)).toBe('none');
    expect(sessionRing({ state: 'readonly' }, true)).toBe('none');
    expect(sessionRing({ state: 'stopped' }, true)).toBe('none');
  });

  it('stays red at rest after a turn that failed, and after nothing else', () => {
    for (const state of ['idle', 'readonly'] as const) {
      expect(sessionRing({ state, activity: activity('failed') }, true)).toBe('failed');
      expect(sessionRing({ state, activity: activity('reply') }, true)).toBe('none');
      expect(sessionRing({ state, activity: activity('limit') }, true)).toBe('none');
      expect(sessionRing({ state, activity: null }, true)).toBe('none');
    }
    expect(sessionRing({ state: 'stopped', activity: activity('failed') }, true)).toBe('none');
    expect(sessionRing({ state: 'running', activity: activity('failed') }, true)).toBe('working');
  });

  it('is gone while the device is offline, whatever the session last reported', () => {
    const states: SessionState[] = ['running', 'needs_approval', 'error', 'idle'];
    for (const state of states) {
      expect(sessionRing({ state, activity: activity('failed') }, false)).toBe('none');
    }
  });

  it('claims nothing for a state it has never heard of', () => {
    expect(sessionRing({ state: 'hibernating' as SessionState }, true)).toBe('none');
  });
});
