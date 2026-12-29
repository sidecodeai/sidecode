/** One moment of a composer: the session, what its device can do, and what the field holds. */
import {
  canSetOption,
  canStop,
  canTakeOver,
  cardWaits,
  composerPlaceholder,
  fieldName,
  roundFace,
  takesFiles,
} from '../../../src/features/chat/composerState';
import type { AgentInfo, Session, SessionState, SharedSettingKey } from '../../../src/protocol/types';
import { words } from '../bothLanguages';
import { sessionWith } from '../protocol';

interface Moment {
  readonly online: boolean;
  /** A question waits for this field. */
  readonly answering: boolean;
  /** The field holds a message that was taken out of the queue. */
  readonly editing: boolean;
  readonly drafted: boolean;
  readonly ready: boolean;
}

export interface Question extends Moment {
  readonly name: string;
  readonly session: Session;
  readonly agent?: AgentInfo;
}

export type Holder = Session['control'];

/** Whose session it is, by its agent, and who has it. */
export const held =
  (control: Holder, agent: AgentInfo) =>
  (name: string, state: SessionState, moment: Partial<Moment> = {}): Question =>
    question(name, sessionWith({ agent: agent.agent, state, control }), agent, moment);

/** The same before the device has said what its agents can do. */
export const unknown =
  (control: Holder, agent: string) =>
  (name: string, state: SessionState, moment: Partial<Moment> = {}): Question =>
    question(name, sessionWith({ agent, state, control }), undefined, moment);

const question = (name: string, session: Session, agent: AgentInfo | undefined, moment: Partial<Moment>): Question => ({
  name,
  session,
  ...(agent === undefined ? {} : { agent }),
  online: moment.online ?? true,
  answering: moment.answering ?? false,
  editing: moment.editing ?? false,
  drafted: moment.drafted ?? false,
  ready: moment.ready ?? false,
});

const SETTINGS: readonly SharedSettingKey[] = ['model', 'permission_mode', 'effort', 'speed'];

export function composerAt({ session, online, answering, editing, drafted, ready, ...rest }: Question): object {
  const agent = rest.agent ?? null;
  const stoppable = canStop(session, agent, online);
  return {
    placeholder: words(() => composerPlaceholder({ session, agent, deviceOnline: online, answering, editing })),
    fieldName: words(() => fieldName(session)),
    button: roundFace({ drafted, ready, answering, stoppable, waiting: cardWaits(session) }),
    mayStop: stoppable,
    mayTakeOver: canTakeOver(session, agent, online),
    takesFiles: takesFiles(session, agent),
    maySet: SETTINGS.filter((setting) => canSetOption(session, agent, setting)),
  };
}
