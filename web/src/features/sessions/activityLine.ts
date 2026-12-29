/**
 * The second line of a session's row: what it is doing, or what it last said.
 * It reads the summary alone (A73), so a list never opens a conversation to
 * describe it.
 */
import type { Session } from '../../protocol/types';
import { andMore, filesNamed } from '../../lib/filesNamed';
import { tildePath } from '../../lib/format';
import { nowPhrase, stepKind } from '../../lib/steps';
import { strings } from '../../strings';
import { quotaResumeText, timeText } from '../chat/resume';

export interface ActivityLine {
  /** The state in words, where it needs the person: drawn before the rest, in the state's colour. */
  lead: { tone: 'waiting' | 'failed'; text: string } | null;
  text: string;
}

/**
 * What needs the person comes first, then what is happening, then what was said
 * last, and where the session runs when there is nothing to say. An offline
 * device is not doing anything it last reported, so only its last words count.
 */
export function activityLine(session: Session, online: boolean, now: number): ActivityLine {
  if (!online) return plain(lastWords(session));
  if (session.resume) return plain(quotaResumeText(session.resume.at, session.resume.estimated, now));
  switch (session.state) {
    case 'needs_approval':
      return led('waiting', strings.list.needsApproval, activityText(session, 'ask'));
    case 'needs_input':
      return led('waiting', strings.list.needsInput, activityText(session, 'ask'));
    case 'error':
      return led('failed', strings.list.failed, whatWentWrong(session, now));
    case 'running':
      return plain(withSubagents(session, now));
    case 'starting':
      return plain(strings.list.starting);
    case 'idle':
    case 'readonly':
      return resting(session, now);
    default:
      return plain(lastWords(session));
  }
}

const plain = (text: string): ActivityLine => ({ lead: null, text });

const led = (tone: 'waiting' | 'failed', lead: string, text: string): ActivityLine => ({
  lead: { tone, text: lead },
  text,
});

type ActivityKind = NonNullable<Session['activity']>['kind'];

/** The activity's words when it is of this kind; one left from another state says nothing here. */
function activityText({ activity }: Session, kind: ActivityKind): string {
  if (activity?.kind !== kind) return '';
  const { first, more } = filesNamed(stepKind(activity.tool_kind), { title: activity.text ?? '' });
  return andMore(first, more);
}

function lastWords(session: Session): string {
  return activityText(session, 'reply') || tildePath(session.cwd);
}

function resting(session: Session, now: number): ActivityLine {
  switch (session.activity?.kind) {
    case 'failed':
      return led('failed', strings.list.failed, whatWentWrong(session, now));
    case 'limit':
      return plain(outOfQuota(session, now));
    case 'reply':
      return plain(lastWords(session));
    default:
      return plain(session.control === 'terminal' ? strings.list.inTerminal : tildePath(session.cwd));
  }
}

function whatWentWrong(session: Session, now: number): string {
  if (session.activity?.kind === 'limit') return outOfQuota(session, now);
  return activityText(session, 'failed') || (session.state_detail ?? '');
}

function outOfQuota(session: Session, now: number): string {
  const back = session.activity?.resets_at;
  return back ? strings.list.quotaBack(timeText(back, now)) : strings.list.outOfQuota;
}

/**
 * A76: how many sub-agents are at work, before what the session's own agent is at. Where that has
 * nothing to say, having handed the work over, they are what is going on.
 */
function withSubagents(session: Session, now: number): string {
  const count = session.subagents?.working ?? 0;
  if (count === 0) return working(session, now);
  const own = ['step', 'think', 'write'].includes(session.activity?.kind ?? '');
  if (!own) return strings.subagents.atWork(count);
  return `${strings.subagents.count(count)} · ${working(session, now)}`;
}

function working(session: Session, now: number): string {
  const activity = session.activity;
  switch (activity?.kind) {
    case 'step': {
      const kind = stepKind(activity.tool_kind);
      const object = activityText(session, 'step');
      // "Reading" of nothing named says less than how long it has been going.
      if (object === '' && kind !== 'todo') return workingFor(session, now);
      // What the agent says a command is for has a verb of its own.
      return activity.described ? `${strings.steps.beforeDescription(object)}${object}` : nowPhrase(kind, object);
    }
    case 'think':
      return strings.list.thinking;
    case 'write':
      return strings.list.writing;
    default:
      return workingFor(session, now);
  }
}

/** A gateway older than A73 says only since when; the first minute is not worth counting. */
function workingFor(session: Session, now: number): string {
  const elapsed = session.turn ? now - session.turn.started_at : 0;
  const minutes = Math.floor(elapsed / 60_000);
  if (minutes < 1) return strings.list.working;
  return strings.list.workingFor(
    minutes < 60 ? strings.format.minutes(minutes) : strings.format.hours(Math.floor(minutes / 60)),
  );
}
