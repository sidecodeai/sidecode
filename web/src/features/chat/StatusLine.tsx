import type { ReactNode } from 'react';
import { AgentDisc } from '../../components/AgentDisc';
import { phrase } from '../../components/phrase';
import { sessionRing } from '../../components/sessionRing';
import type { Session, ToolCallEvent } from '../../protocol/types';
import { useDevices } from '../../stores/devices';
import type { TimelineState } from '../../stores/timeline';
import { agentLabel, strings } from '../../strings';
import { currentActivity, type Activity } from './currentActivity';
import { useRequestAtEnd } from './requestAtEnd';
import { nowWords, thingOf, toolKindOf } from './stepWords';
import { turnSince, turnUnderWay } from './turnUnderWay';
import { useElapsed } from './useElapsed';

interface Props {
  session: Session;
  deviceOnline: boolean;
  /** The conversation the line stands at the end of. */
  timeline: TimelineState;
}

/**
 * The end of the transcript: what the agent is doing now and for how long, or
 * what keeps it from going on. A session at rest has no such line. Right under
 * the card of a request it is only heard, for the card says already what is
 * waited for, and so is that a terminal holds the session, which the composer
 * says under it.
 */
export function StatusLine({ session, deviceOnline, timeline }: Props) {
  const device = useDevices((s) => s.devices.find(({ device_id: id }) => id === session.device_id)?.name);
  const requestAtEnd = useRequestAtEnd();
  if (!deviceOnline) {
    return <Line session={session} faded words={device ? strings.steps.offline(device) : strings.status.offline} />;
  }

  const working = session.state === 'running';
  const words = working ? strings.status.working(agentLabel(session.agent)) : atRest(session);
  const held = session.control === 'terminal';
  if (words === null && !held) return null;
  return (
    <Line
      session={session}
      words={words}
      held={held}
      heardOnly={words === null || (requestAtEnd && waitsForPerson(session))}
      doing={working ? <Doing session={session} timeline={timeline} /> : undefined}
    />
  );
}

const waitsForPerson = ({ state }: Session): boolean => state === 'needs_approval' || state === 'needs_input';

/** What is said of a session whose agent is not at work, or null where there is nothing to say. */
function atRest({ state, state_detail: detail, agent }: Session): string | null {
  switch (state) {
    case 'starting':
      return strings.steps.starting(agentLabel(agent));
    case 'needs_approval':
      return strings.steps.needsApproval;
    case 'needs_input':
      return strings.steps.needsInput;
    case 'error':
      // Empty words would leave a line that says nothing.
      return detail || strings.list.failed;
    case 'stopped':
      return strings.steps.stopped;
    default:
      return null;
  }
}

interface LineProps {
  session: Session;
  /** Its device is offline, so nothing is known of what the agent is doing. */
  faded?: boolean;
  /** What the line says, or null at rest. It is read out when it changes. */
  words: string | null;
  /** Its terminal holds it, which is read out after the words. */
  held?: boolean;
  /** There is nothing to draw: something beside the line shows the same already. */
  heardOnly?: boolean;
  /**
   * What is shown instead while the agent is at work. It goes from step to step
   * and counts the seconds, so someone listening hears the words only.
   */
  doing?: ReactNode;
}

function Line({ session, faded = false, words, held = false, heardOnly = false, doing }: LineProps) {
  const ring = sessionRing(session, !faded);
  // The box around the words stays where it is, and the words in it: what is
  // heard is a change of words that were there before.
  return (
    <div className={heardOnly ? undefined : 'status-line'} data-ring={ring}>
      {heardOnly ? null : <AgentDisc agent={session.agent} ring={ring} size="line" plain faded={faded} />}
      <div className={heardOnly ? 'sr-only' : 'status-words'}>
        <span aria-live="polite" className={doing ? 'sr-only' : undefined}>
          {words}
          {held ? (
            <span className="sr-only">
              {words === null ? null : ' · '}
              {strings.steps.inTerminal}
            </span>
          ) : null}
        </span>
        {doing}
      </div>
    </div>
  );
}

/** The step the agent is on and for how long. */
function Doing({ session, timeline }: { session: Session; timeline: TimelineState }) {
  const turn = turnUnderWay(timeline, turnSince(session, true));
  const activity = turn && currentActivity(timeline, turn);
  return (
    <span className="status-now">
      {activity ? <Now activity={activity} /> : strings.bar.state.working}
    </span>
  );
}

function Now({ activity }: { activity: Activity }) {
  const elapsed = useElapsed(activity.since);
  return (
    <>
      {activity.kind === 'tool' ? <CallWords call={activity.call} /> : strings.steps[activity.kind]}
      {elapsed ? <span className="status-time">{elapsed}</span> : null}
    </>
  );
}

function CallWords({ call }: { call: ToolCallEvent }) {
  const kind = toolKindOf(call);
  const thing = thingOf(kind, call);
  return (
    <span className="status-step" title={thing.whole}>
      {phrase(nowWords(kind, thing), { a: thing.name })}
    </span>
  );
}
