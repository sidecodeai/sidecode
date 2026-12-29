import type { ReactNode } from 'react';
import { Square, SquareCheck } from 'lucide-react';
import { andMore, filesNamed } from '../../../lib/filesNamed';
import { duration } from '../../../lib/format';
import type { ToolCallEvent } from '../../../protocol/types';
import type { TimelineItem } from '../../../stores/timeline';
import { strings } from '../../../strings';
import { toolKindOf } from '../stepWords';
import { DiffView } from './DiffView';
import { OutputBox } from './OutputBox';
import { stepInput, titleOf, type TodoLine } from './stepInput';
import { isCut } from './toolCut';
import '../steps.css';

interface Props {
  item: TimelineItem;
  fetching: boolean;
  onFetch: () => void;
}

/** What is under a step's line once the reader opens it. */
export function StepDetails({ item: { event, full }, fetching, onFetch }: Props) {
  return (
    <div className="step-details">
      {event.kind === 'thinking' ? <p className="step-thought">{event.text}</p> : null}
      {event.kind === 'tool_call' ? <ToolDetails event={event} /> : null}
      {event.kind === 'tool_call' && isCut(event) && !full ? <Rest fetching={fetching} onFetch={onFetch} /> : null}
    </div>
  );
}

/** Everything the device said of a tool call: what it was, what it was given, what came of it. */
function ToolDetails({ event }: { event: ToolCallEvent }) {
  const kind = toolKindOf(event);
  const { notes, command, prompt, todos, rest } = stepInput(event, kind);
  const { first, more } = filesNamed(kind, event);
  const titled = kind !== 'shell' && titleOf(event) !== undefined;
  const about = [event.tool, titled ? andMore(first, more) : undefined, ...notes, ...endOf(event, more)].filter(
    (part) => part !== undefined,
  );
  const named = (part: string): string => `${event.block_id}:${part}`;
  const ran = kind === 'shell' || command !== undefined;
  const silent = ran && !event.output && event.status !== 'running' && !isCut(event);
  return (
    <>
      <p className="step-about facts">
        {about.map((part, index) => (
          <span key={index}>{part}</span>
        ))}
      </p>
      {command === undefined ? null : (
        <OutputBox text={command} command copyLabel={strings.steps.copy} name={named('command')} />
      )}
      {prompt === undefined ? null : <OutputBox text={prompt} prose name={named('prompt')} />}
      {todos === undefined ? null : <Todos lines={todos} />}
      {rest === undefined ? null : (
        <Part label={strings.chat.input}>
          <OutputBox text={JSON.stringify(rest, null, 2)} wrap name={named('input')} />
        </Part>
      )}
      {event.diff ? <DiffView diff={event.diff} others={more} name={named('diff')} /> : null}
      {event.diff?.patch && event.diff.patch_truncated ? <p className="step-note">{strings.approvals.cut}</p> : null}
      {event.output ? (
        <Part label={strings.steps.output}>
          <OutputBox text={event.output} live={event.status === 'running'} name={named('output')} />
        </Part>
      ) : null}
      {silent ? <p className="step-note">{strings.steps.noOutput}</p> : null}
    </>
  );
}

/** The device's summary, whole, unless the title says as much already, and how long it took. */
function endOf({ summary, title, duration_ms: took }: ToolCallEvent, moreFiles: number): (string | undefined)[] {
  const said = summary === title || summary === `${moreFiles + 1} files`;
  return [said ? undefined : summary, took === undefined ? undefined : duration(took)];
}

function Part({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="step-part">
      <span className="step-label">{label}</span>
      {children}
    </div>
  );
}

/** A60: what the device left out, while it is fetched or to fetch again. */
function Rest({ fetching, onFetch }: { fetching: boolean; onFetch: () => void }) {
  return (
    <p className="step-note">
      {fetching ? (
        strings.common.loading
      ) : (
        <button type="button" className="link-btn" onClick={onFetch}>
          {strings.chat.openFullOutput}
        </button>
      )}
    </p>
  );
}

function Todos({ lines }: { lines: readonly TodoLine[] }) {
  return (
    <ul className="step-todos">
      {lines.map(({ text, done }, index) => (
        <li key={index} data-done={done || undefined}>
          {done ? <SquareCheck size={15} aria-hidden /> : <Square size={15} aria-hidden />}
          {text}
        </li>
      ))}
    </ul>
  );
}
