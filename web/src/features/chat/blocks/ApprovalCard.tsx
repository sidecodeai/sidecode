import { useId, useMemo, type ReactNode } from 'react';
import { Obj, phrase } from '../../../components/HintRow';
import { andMore } from '../../../lib/filesNamed';
import { optionLabel } from '../../../lib/optionLabel';
import { isFileKind } from '../../../lib/steps';
import type { ApprovalEvent } from '../../../protocol/types';
import { strings } from '../../../strings';
import { AccessList } from '../cards/AccessList';
import { grantWords } from '../cards/accessAsked';
import { approvalAsk, type ApprovalAsk } from '../cards/approvalAsk';
import type { AskKind } from '../cards/askKind';
import { AskFields } from '../cards/AskFields';
import { AskNotes } from '../cards/AskNotes';
import { CommandBlock } from '../cards/CommandBlock';
import { CutNote } from '../cards/CutNote';
import { DecisionButtons } from '../cards/DecisionButtons';
import { approvalEnding, byStyle, namesChoice } from '../cards/ending';
import { PlaceLine } from '../cards/PlaceLine';
import { AskHead, RequestCard } from '../cards/RequestCard';
import { RequestedChange } from '../cards/RequestedChange';
import { useAsker } from '../cards/useAsker';
import { useBusyOption } from '../cards/useBusyOption';
import { VisiblePath, VisibleText } from '../cards/VisibleText';
import { OutputBox } from './OutputBox';
import { inShort } from './patchLines';
import { PlanCard } from './PlanCard';

interface Props {
  event: ApprovalEvent;
  /** The session that asks, as `<device>/<session>`. */
  sessionKey: string;
  onDecide: (requestId: string, optionId: string, message?: string) => Promise<void>;
}

export function ApprovalCard(props: Props) {
  if (props.event.approval_kind === 'plan') return <PlanCard {...props} />;
  return <ToolApprovalCard {...props} />;
}

/** What an agent wants to do, whole, and the options it offers for it. */
function ToolApprovalCard({ event, sessionKey, onDecide }: Props) {
  const { who, device, cwd } = useAsker(sessionKey);
  const { busy, run } = useBusyOption();
  const titleId = useId();
  const ask = useMemo(() => approvalAsk(event), [event]);
  const pending = event.status === 'pending';
  const options = byStyle(event.options).map((o) => ({ ...o, label: optionLabel(o.label) }));
  const { reason } = ask;

  return (
    <RequestCard
      className="approval"
      ending={pending ? null : approvalEnding(event).ending}
      about={<Settled event={event} ask={ask} />}
      labelledBy={titleId}
    >
      <AskHead
        id={titleId}
        lead={reason ? strings.approvals.wants[ask.kind](who) : undefined}
        title={reason ? <VisibleText text={reason} /> : wish(ask, who)}
      />
      {ask.command !== null ? <CommandBlock command={ask.command} /> : null}
      {ask.grants ? <AccessList grants={ask.grants} /> : null}
      <InFull ask={ask} titled={!reason} />
      <RequestedChange ask={ask} sent={event.diff} />
      <AskNotes notes={ask.notes} />
      <AskFields fields={ask.fields} />
      {ask.cut ? <CutNote sessionKey={sessionKey} blockId={event.block_id} /> : null}
      <PlaceLine
        device={device}
        cwd={ask.cwd ?? cwd}
        details={ask.more ? <RawInput event={event} named={saysTool(ask, event)} /> : undefined}
      />
      {pending ? (
        <DecisionButtons
          options={options}
          busy={busy}
          onPress={(option) => void run(option.id, () => onDecide(event.request_id, option.id))}
        />
      ) : null}
    </RequestCard>
  );
}

/** The whole wish in one sentence: "Claude Code wants to edit tokens.py". */
function wish(ask: ApprovalAsk, who: string): ReactNode {
  if (ask.kind === 'shell') return strings.approvals.runThis(who);
  const words = strings.approvals.wants[ask.kind](who);
  if (ask.object === '') return words;
  return (
    <>
      {words} {withOthers(thing(ask.kind, ask.object), ask.others)}
    </>
  );
}

/**
 * Under the title: the thing in full, or how many files a change is to and how
 * much of them, since each of those has a card with its name.
 */
function InFull({ ask, titled }: { ask: ApprovalAsk; titled: boolean }) {
  const { kind, object, others, full, diff } = ask;
  if (diff && others > 0) {
    return <p className="ask-object">{`${strings.approvals.files(others + 1)} · ${inShort(diff)}`}</p>;
  }
  // With a reason for its title the card has not said yet what the thing is.
  const line = titled || kind === 'shell' ? full : (full ?? object);
  if (!line) return null;
  return (
    <p className="ask-object mono" dir="ltr">
      {withOthers(thing(kind, line), titled ? 0 : others)}
    </p>
  );
}

/** The thing by its name or in full. A file's is a path, the lines of which end between its names. */
const thing = (kind: AskKind, text: string): ReactNode =>
  kind !== 'access' && isFileKind(kind) ? <VisiblePath path={text} /> : <VisibleText text={text} />;

/** The thing asked for, and behind the first of several files how many more there are. */
const withOthers = (object: ReactNode, others: number): ReactNode => phrase(andMore('{a}', others), { a: object });

const saysTool = ({ object, full }: ApprovalAsk, { tool }: ApprovalEvent): boolean =>
  object === tool || full === tool;

/** Everything the tool was given, under the agent's name for the tool unless the card has it already. */
function RawInput({ event, named }: { event: ApprovalEvent; named: boolean }) {
  return (
    <>
      {named ? null : (
        <p className="ask-tool">
          <VisibleText text={event.tool} />
        </p>
      )}
      <OutputBox
        text={JSON.stringify(event.input, null, 2)}
        copyLabel={strings.steps.copy}
        draw={(text) => <VisibleText text={text} />}
      />
    </>
  );
}

/** Behind "You allowed": what was asked for, and the option where that says more. */
function Settled({ event, ask }: { event: ApprovalEvent; ask: ApprovalAsk }) {
  const ended = approvalEnding(event);
  const object = ask.kind === 'access' ? accessWords(ask) : ask.object;
  return (
    <>
      {' · '}
      {phrase(strings.approvals.asked[ask.kind], {
        a: withOthers(
          <Obj title={object}>
            <VisibleText text={object} />
          </Obj>,
          ask.others,
        ),
      })}
      {ended.choice && namesChoice(ended) ? (
        <span className="ask-aside">{` · ${optionLabel(ended.choice.label)}`}</span>
      ) : null}
    </>
  );
}

const accessWords = ({ grants }: ApprovalAsk): string =>
  grants?.map(grantWords).join(strings.approvals.separator) ?? strings.approvals.access.more;
