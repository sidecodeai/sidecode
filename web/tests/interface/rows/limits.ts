/** A turn the usage limit ended, which Simple tells in one row. */
import { at, CLAUDE_WORDS, CODEX_WORDS, endedAtLimit, resume, scheduled, wentWrong } from '../../limitStops';
import { asked, said, thought, turnEnded, type Event } from '../events';
import { conversation } from './conversation';

/** Noon of the day in the events. */
const NOON = { now: at(12, 0) };
const NO_TIME = { resets_at: null };

const stop = (name: string, ...events: Event[]) => conversation(name, events, NOON);

const claudeStop = [wentWrong(CLAUDE_WORDS), endedAtLimit(), scheduled()];
const moved = resume('rescheduled', { at: at(16, 20) });
const given = resume('cancelled', { reason: 'you sent a message' });
const dropped = resume('dropped', { reason: 'the usage limit was reached three times' });

export const limits = [
  stop('what the agent said of it, the end and the time to go on at', asked('u1'), ...claudeStop),
  stop('an agent that says it in its reply as well', asked('u1'), said('a1', CLAUDE_WORDS), ...claudeStop),
  stop(
    'an error before the one about the limit has a row of its own',
    asked('u1'),
    wentWrong('codex error'),
    wentWrong(CODEX_WORDS),
    endedAtLimit(),
    scheduled(),
  ),
  stop('an agent that says it only in its reply', asked('u1'), said('a1', 'Individual quota reached.'), endedAtLimit(), scheduled()),
  stop('a session that does not go on by itself', asked('u1'), wentWrong(CLAUDE_WORDS), endedAtLimit()),
  stop('nothing but the end, and no time anybody knows', asked('u1'), endedAtLimit(NO_TIME)),
  stop('an error that was said twice in the same words', wentWrong(CODEX_WORDS), wentWrong(CODEX_WORDS), endedAtLimit()),
  stop(
    'an error whose code is the limit, before one in other words',
    wentWrong('429', { code: 'rate_limit' }),
    wentWrong(CODEX_WORDS),
    endedAtLimit(),
  ),
  stop('an error about something else', wentWrong('the connection was lost', { code: 'internal' }), endedAtLimit()),
  stop(
    'an error with something between it and the end',
    wentWrong(CODEX_WORDS),
    asked('unread', 'and the docs', { source: 'queue' }),
    endedAtLimit(),
  ),
  stop('a turn that failed for another reason', wentWrong('boom'), turnEnded('error')),
  stop('a time the device worked out by itself', endedAtLimit(NO_TIME), scheduled({ estimated: true })),
  stop('a time that was moved counts, not the one before it', endedAtLimit(), scheduled(), moved),
  stop('a time that was given up is news of its own', endedAtLimit(), scheduled(), moved, given),
  stop('the third stop in a row, after which the device tries no further', wentWrong(CLAUDE_WORDS), endedAtLimit(), dropped),
  stop('a time that was set again after a try, which draws nothing', endedAtLimit(), scheduled(), resume('fired'), moved),
  stop('a time that was set without a stop', asked('u1'), scheduled()),
  stop('a time that was set after one was given up', endedAtLimit(), resume('cancelled'), scheduled()),
  stop(
    'the limit hit twice',
    ...claudeStop,
    asked('go on', 'Continue where you left off.', { source: 'resume' }),
    wentWrong(CLAUDE_WORDS),
    endedAtLimit(),
    resume('rescheduled', { at: at(20, 50), attempts: 1 }),
  ),
  conversation('a time on another day', [endedAtLimit(), scheduled()], { now: at(12, 0) - 24 * 60 * 60_000 }),
  conversation('a stop at Detailed, a row for each part of it', claudeStop, { ...NOON, detail: 'detailed' }),
  stop('steps before a stop stay what they were', asked('u1'), thought('th1'), ...claudeStop),
];
