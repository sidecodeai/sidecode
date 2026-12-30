import { describe, expect, it } from 'vitest';
import {
  canSetOption,
  canStop,
  canTakeOver,
  cardWaits,
  composerPlaceholder,
  inTurn,
  roundFace,
  takesFiles,
  waitsForReply,
} from '../src/features/chat/composerState';
import { strings } from '../src/strings';
import { claudeAgent, claudeNoShim, codexAgent, sessions } from '../mock/fixtures';
import type { Session, SessionState } from '../src/protocol/types';

const base = sessions[0] as Session;
const session = (patch: Partial<Session>): Session => ({ ...base, ...patch });

const TURN: SessionState[] = ['starting', 'running', 'needs_approval', 'needs_input'];
const REST: SessionState[] = ['idle', 'error', 'stopped', 'readonly'];

describe('a turn', () => {
  it.each(TURN)('is under way in %s', (state) => {
    expect(inTurn({ state })).toBe(true);
  });

  it.each(REST)('is not under way in %s', (state) => {
    expect(inTurn({ state })).toBe(false);
  });

  it('waits on a card only for an approval or an answer', () => {
    expect(TURN.filter((state) => cardWaits({ state }))).toEqual(['needs_approval', 'needs_input']);
    expect(REST.some((state) => cardWaits({ state }))).toBe(false);
  });
});

describe('Stop', () => {
  it.each(TURN)('is offered in %s to a session the device runs, while it is online', (state) => {
    expect(canStop(session({ state, control: 'remote' }), claudeAgent, true)).toBe(true);
    expect(canStop(session({ state, control: 'remote' }), claudeAgent, false)).toBe(false);
  });

  it.each(REST)('is not offered in %s', (state) => {
    expect(canStop(session({ state, control: 'remote' }), claudeAgent, true)).toBe(false);
  });

  // A7: the turn is the terminal's until the session is taken over.
  it.each(TURN)('is the terminal’s in %s while the terminal has the session', (state) => {
    expect(canStop(session({ state, control: 'terminal' }), claudeAgent, true)).toBe(false);
  });

  // A10: the attachment has to carry an interrupt.
  it('follows the attachment on a shared session', () => {
    const shared = session({ state: 'running', control: 'shared' });
    expect(canStop(shared, claudeAgent, true)).toBe(true);
    expect(canStop(shared, claudeAgent, false)).toBe(false);
    expect(canStop(shared, claudeNoShim, true)).toBe(false);
    expect(canStop(shared, null, true)).toBe(false);
  });

  // The safety control is the session's, so an agent the page does not know yet keeps it.
  it('needs nothing known of the agent on a session the device runs', () => {
    expect(canStop(session({ state: 'running', control: 'remote' }), null, true)).toBe(true);
  });
});

describe('taking over', () => {
  it('is offered for a session its terminal has, where the agent can be taken over', () => {
    expect(claudeAgent.capabilities).toContain('takeover');
    expect(canTakeOver(session({ control: 'terminal' }), claudeAgent, true)).toBe(true);
    expect(codexAgent.capabilities).not.toContain('takeover');
    expect(canTakeOver(session({ control: 'terminal' }), codexAgent, true)).toBe(false);
    expect(canTakeOver(session({ control: 'terminal' }), null, true)).toBe(false);
  });

  it('is not offered while the device that would do it is offline', () => {
    expect(canTakeOver(session({ control: 'terminal' }), claudeAgent, false)).toBe(false);
  });

  it('has nothing to take on a session that is not the terminal’s', () => {
    expect(canTakeOver(session({ control: 'remote' }), claudeAgent, true)).toBe(false);
    expect(canTakeOver(session({ control: 'shared' }), claudeAgent, true)).toBe(false);
    expect(canTakeOver(session({ control: 'none' }), claudeAgent, true)).toBe(false);
  });
});

describe('what the device can be asked for', () => {
  it('is every setting of a session it runs, known agent or not', () => {
    expect(canSetOption(session({ control: 'remote' }), claudeAgent, 'permission_mode')).toBe(true);
    expect(canSetOption(session({ control: 'remote' }), null, 'model')).toBe(true);
  });

  // A40: one setting at a time, as the attachment carries them.
  it('is what the attachment carries on a shared session', () => {
    const shared = session({ control: 'shared' });
    expect(canSetOption(shared, claudeAgent, 'model')).toBe(true);
    expect(canSetOption(shared, claudeAgent, 'permission_mode')).toBe(false);
    expect(canSetOption(shared, null, 'model')).toBe(false);
  });

  it('is no setting at all while the terminal has the session', () => {
    expect(canSetOption(session({ control: 'terminal' }), claudeAgent, 'model')).toBe(false);
  });

  // A49: files reach a shared session only where the device says so.
  it('is a file wherever one can reach the agent', () => {
    expect(takesFiles(session({ control: 'remote' }), null)).toBe(true);
    expect(takesFiles(session({ control: 'shared' }), claudeAgent)).toBe(true);
    expect(takesFiles(session({ control: 'shared' }), claudeNoShim)).toBe(
      claudeNoShim.shared_attachments === true,
    );
    expect(takesFiles(session({ control: 'shared' }), null)).toBe(false);
  });
});

describe('the placeholder', () => {
  const says = (
    patch: Partial<Session>,
    rest: Partial<Parameters<typeof composerPlaceholder>[0]> = {},
  ) =>
    composerPlaceholder({
      session: session({ control: 'remote', ...patch }),
      agent: claudeAgent,
      deviceOnline: true,
      answering: false,
      editing: false,
      ...rest,
    });

  it('names the agent while nothing runs', () => {
    expect(says({ agent: 'claude', state: 'idle' })).toBe('Ask Claude Code to do something');
    expect(says({ agent: 'codex', state: 'idle' }, { agent: codexAgent })).toBe(
      'Ask Codex to do something',
    );
  });

  it('says when a message typed during a turn is read', () => {
    expect(says({ state: 'running' })).toBe(strings.compose.queue);
    expect(says({ state: 'running', agent: 'codex' }, { agent: codexAgent })).toBe(
      strings.compose.steer,
    );
  });

  it('points past an approval that waits', () => {
    expect(says({ state: 'needs_approval' })).toBe(strings.compose.afterApproval);
  });

  it('asks for the answer of a question that waits for the field', () => {
    expect(says({ state: 'needs_input' }, { answering: true })).toBe(strings.compose.answer);
  });

  // A43: an edited message goes back into the line, which steers nothing.
  it('says the queue while a queued message is edited', () => {
    expect(says({ state: 'running', agent: 'codex' }, { agent: codexAgent, editing: true })).toBe(
      strings.compose.queue,
    );
    expect(says({ state: 'needs_approval' }, { editing: true })).toBe(strings.compose.queue);
  });

  it('puts what keeps the field shut before everything else, the computer first of all', () => {
    const offline = { deviceOnline: false };
    expect(says({ state: 'needs_approval', control: 'terminal' })).toBe(strings.compose.terminal);
    expect(says({ state: 'needs_approval' }, offline)).toBe(strings.compose.offline);
    expect(says({ state: 'running', control: 'terminal' }, offline)).toBe(strings.compose.offline);
  });
});

describe('waiting for a message, which a suggested reply needs (A83)', () => {
  const EMPTY = { text: '', attachments: [], editing: null };
  const waiting = {
    session: session({ state: 'idle', control: 'remote' }),
    deviceOnline: true,
    question: null,
    queue: [],
    draft: EMPTY,
    writing: false,
  };
  type Input = Parameters<typeof waitsForReply>[0];

  it('is an agent at rest, a person who may write to it here, and an empty field', () => {
    expect(waitsForReply(waiting)).toBe(true);
    expect(waitsForReply({ ...waiting, session: session({ state: 'idle', control: 'shared' }) })).toBe(true);
  });

  it.each<[string, Partial<Input>]>([
    ...[...TURN, 'error', 'stopped', 'readonly'].map((state): [string, Partial<Input>] => [
      `a session in ${state}`,
      { session: session({ state: state as SessionState, control: 'remote' }) },
    ]),
    ['a session its terminal has', { session: session({ state: 'idle', control: 'terminal' }) }],
    ['a computer that is offline', { deviceOnline: false }],
    ['a question', { question: {} as Input['question'] }],
    ['a queued message', { queue: [{ id: 'q', text: 'next', ts: 1 }] }],
    ['a word, a space alone included', { draft: { ...EMPTY, text: ' ' } }],
    ['a file', { draft: { ...EMPTY, attachments: [{} as Input['draft']['attachments'][number]] } }],
    ['a queued message being edited', { draft: { ...EMPTY, editing: {} as Input['draft']['editing'] } }],
    ['a dictation', { writing: true }],
  ])('is not with %s', (_, over) => {
    expect(waitsForReply({ ...waiting, ...over })).toBe(false);
  });
});

describe('the round button', () => {
  const face = (patch: Partial<Parameters<typeof roundFace>[0]>) =>
    roundFace({
      drafted: false,
      ready: false,
      answering: false,
      stoppable: false,
      waiting: false,
      ...patch,
    });

  it('sends what is held, whether or not a turn runs', () => {
    const send = { action: 'send', tone: 'ink', disabled: false };
    expect(face({ drafted: true, ready: true })).toEqual(send);
    expect(face({ drafted: true, ready: true, stoppable: true })).toEqual(send);
    expect(face({ drafted: true, ready: true, stoppable: true, waiting: true })).toEqual(send);
  });

  it('answers while a question waits for the field', () => {
    expect(face({ drafted: true, ready: true, answering: true, stoppable: true })).toEqual({
      action: 'answer',
      tone: 'ink',
      disabled: false,
    });
  });

  it('keeps its place, shut, for a draft that cannot go', () => {
    expect(face({ drafted: true, stoppable: true })).toEqual({
      action: 'send',
      tone: 'ink',
      disabled: true,
    });
  });

  it('stops the turn when there is nothing to send', () => {
    expect(face({ stoppable: true })).toEqual({ action: 'stop', tone: 'ink', disabled: false });
  });

  it('steps back while a card waits, and still stops', () => {
    expect(face({ stoppable: true, waiting: true })).toEqual({
      action: 'stop',
      tone: 'quiet',
      disabled: false,
    });
  });

  it('is Send at rest with nothing to do', () => {
    expect(face({})).toEqual({ action: 'send', tone: 'quiet', disabled: true });
    expect(face({ answering: true })).toEqual({ action: 'answer', tone: 'quiet', disabled: true });
  });
});
