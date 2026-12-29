/**
 * What Stop leaves behind in the mock, as with a real device: no card that
 * still waits, no call that still runs and no text that is still being written.
 */
import { describe, expect, it } from 'vitest';
import { leftOpen } from '../mock/leftOpen';
import type { SessionEvent } from '../src/protocol/types';
import { isEvent } from './protocolSchema';

const STOPPED = 9_000;

const began: SessionEvent = { seq: 1, ts: 1_000, kind: 'turn_started', turn_id: 'turn-1', trigger: 'remote' };

const text = (seq: number, delta: string): SessionEvent => ({
  seq,
  ts: seq * 1_000,
  kind: 'assistant_text',
  block_id: 'text-1',
  delta,
  done: false,
});

const call = (block_id: string, status: 'running' | 'succeeded'): SessionEvent => ({
  seq: 4,
  ts: 4_000,
  kind: 'tool_call',
  block_id,
  tool: 'Bash',
  tool_kind: 'shell',
  title: 'npm test',
  status,
  started_at: 4_000,
});

const approval: SessionEvent = {
  seq: 5,
  ts: 5_000,
  kind: 'approval',
  block_id: 'card-1',
  request_id: 'req-1',
  tool: 'Bash',
  tool_kind: 'shell',
  title: 'rm -rf build',
  status: 'pending',
  options: [
    { id: 'allow', label: 'Allow', style: 'primary' },
    { id: 'deny', label: 'Deny', style: 'danger' },
  ],
};

describe('a turn that is stopped', () => {
  it('closes what was open, in the order it was opened, with events a device may send', () => {
    const closed = leftOpen([began, text(2, 'Looking at '), text(3, 'the te'), call('call-1', 'running'), approval], STOPPED);

    expect(closed).toMatchObject([
      { block_id: 'text-1', text: 'Looking at the te', done: true },
      { block_id: 'call-1', status: 'cancelled', ended_at: STOPPED, duration_ms: 5_000 },
      { block_id: 'card-1', status: 'expired' },
    ]);
    expect(closed.map(({ ts }) => ts)).toEqual([STOPPED, STOPPED, STOPPED]);
    expect(closed.every(isEvent)).toBe(true);
  });

  it('leaves alone what had ended, and what an earlier turn left', () => {
    const decided: SessionEvent = { ...approval, status: 'resolved', decision: { option_id: 'allow', by: 'remote' } };

    expect(leftOpen([began, call('call-1', 'running'), call('call-1', 'succeeded'), approval, decided], STOPPED)).toEqual([]);
    expect(leftOpen([began, call('call-1', 'running'), { ...began, turn_id: 'turn-2' }], STOPPED)).toEqual([]);
  });
});
