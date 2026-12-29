/**
 * The rule behind the Sessions page's filter by status. It goes by the ring
 * round a session's mark, so each option is a set of rings, and the three that
 * narrow the list share the four looks between them without overlap.
 */
import { describe, expect, it } from 'vitest';
import { sessionRing, type Ring } from '../src/components/sessionRing';
import { matchesStatus, STATUS_FILTERS, type StatusFilter } from '../src/components/statusFilter';
import type { SessionActivity, SessionState } from '../src/protocol/types';

const RINGS: Ring[] = ['none', 'working', 'waiting', 'failed'];
const STATES: SessionState[] = [
  'starting',
  'running',
  'needs_approval',
  'needs_input',
  'idle',
  'readonly',
  'stopped',
  'error',
  // A state this build has never heard of: it claims nothing, and still has to
  // land in exactly one option.
  'compacting' as SessionState,
];
const KINDS: SessionActivity['kind'][] = ['step', 'think', 'write', 'ask', 'reply', 'failed', 'limit'];
const NARROWING = STATUS_FILTERS.filter((filter) => filter !== 'all');

/** The table, written out: the one narrowing option each ring belongs to. */
const OPTION_OF: Record<Ring, StatusFilter> = {
  working: 'running',
  waiting: 'waiting',
  none: 'ended',
  failed: 'ended',
};

/** Every narrowing option that lets a session through, by the ring it draws. */
const optionsOf = (
  state: SessionState,
  { online = true, last }: { online?: boolean; last?: SessionActivity['kind'] } = {},
): StatusFilter[] => {
  const ring = sessionRing({ state, activity: last ? { kind: last, at: 0 } : null }, online);
  return NARROWING.filter((filter) => matchesStatus(filter, ring));
};

describe('matchesStatus', () => {
  it('offers All states, Running, Waiting and Ended, in that order', () => {
    expect(STATUS_FILTERS).toEqual(['all', 'running', 'waiting', 'ended']);
  });

  it('lets every ring through All states, and no ring at all', () => {
    for (const ring of RINGS) expect(matchesStatus('all', ring), ring).toBe(true);
  });

  it('reads Running as the ring that turns, Waiting as the amber one, and Ended as the rest', () => {
    for (const ring of RINGS) {
      for (const filter of NARROWING) {
        expect(matchesStatus(filter, ring), `${filter}, ${ring}`).toBe(OPTION_OF[ring] === filter);
      }
    }
  });

  it('puts every session in exactly one narrowing option, whatever it reports', () => {
    for (const state of STATES) {
      for (const last of [undefined, ...KINDS]) {
        for (const online of [true, false]) {
          const said = `${state}, ${last ?? 'nothing'}, online ${String(online)}`;
          expect(optionsOf(state, { online, last }), said).toHaveLength(1);
        }
      }
    }
  });

  it('calls a turn under way Running', () => {
    expect(optionsOf('starting')).toEqual(['running']);
    expect(optionsOf('running')).toEqual(['running']);
  });

  it('calls a permission or a question to answer Waiting, and nothing else', () => {
    expect(optionsOf('needs_approval')).toEqual(['waiting']);
    expect(optionsOf('needs_input')).toEqual(['waiting']);
    expect(STATES.filter((state) => optionsOf(state).includes('waiting'))).toEqual([
      'needs_approval',
      'needs_input',
    ]);
  });

  it('calls a finished turn, a failed one, a stopped session and a machine that is gone Ended', () => {
    expect(optionsOf('idle')).toEqual(['ended']);
    expect(optionsOf('readonly')).toEqual(['ended']);
    expect(optionsOf('idle', { last: 'failed' })).toEqual(['ended']);
    expect(optionsOf('error')).toEqual(['ended']);
    expect(optionsOf('stopped')).toEqual(['ended']);
    expect(optionsOf('running', { online: false })).toEqual(['ended']);
    expect(optionsOf('needs_approval', { online: false })).toEqual(['ended']);
  });

  it('calls a state it has never heard of Ended, on a reachable machine too', () => {
    expect(optionsOf('compacting' as SessionState)).toEqual(['ended']);
    expect(optionsOf('compacting' as SessionState, { online: false })).toEqual(['ended']);
  });

  /** A list is not laid out again when that is all that changed (`useSettledSessions`). */
  it('never moves a session for what it is doing alone', () => {
    for (const state of STATES) {
      for (const last of KINDS) {
        expect(optionsOf(state, { last }), `${state}, ${last}`).toEqual(optionsOf(state));
      }
    }
  });
});
