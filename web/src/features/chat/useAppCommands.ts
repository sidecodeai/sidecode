/**
 * A82 — what the app's own commands do from a conversation's field (`docs/DESIGN.md` § "The composer",
 * **What a terminal's settings commands do here**). Each opens the control that is there anyway, so what a
 * command can do is what this conversation's controls allow at that moment.
 */
import { useRef, useState, type RefObject } from 'react';
import type { AgentInfo, Session } from '../../protocol/types';
import { useSessions } from '../../stores/sessions';
import { strings } from '../../strings';
import { canRename, checkName, NAME_LIMIT, renameFailure, trimName } from '../sessions/rename';
import type { AppControl } from './appCommands';
import { canSetOption } from './composerState';
import type { PickersHandle } from './OptionPickers';

interface Options {
  session: Session;
  agent: AgentInfo | null;
  deviceOnline: boolean;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  /** Opens the new-session page for another one where this one is. */
  onStartLike: (() => void) | undefined;
  /** The page can go to another conversation, one of the past included (`usePastSessions`). */
  canLeave: boolean;
}

/** The controls that open or act as soon as their command is sent. `/resume` has its list behind it instead. */
type Ready = Exclude<AppControl, 'resume'>;

export interface AppCommands {
  /** What the conversation has a control for now. */
  can: readonly AppControl[];
  /**
   * Opens the control, or does at once what the words behind the command say. Answers why not where they
   * cannot be used; `onRefused` is told of a refusal that comes later.
   */
  run: (control: Ready, argument: string | undefined, onRefused: (reason: string) => void) => string | null;
  /** The words of the row whose lists the commands open. */
  pickersRef: RefObject<PickersHandle | null>;
  /** The session as it was when its rename dialog was asked for; null while that is shut. */
  renaming: Session | null;
  onRenamed: () => void;
}

/** The controls of this conversation that can be used now, whatever the turn is doing. */
export function controlsOf(session: Session, agent: AgentInfo | null, deviceOnline: boolean): AppControl[] {
  const offers = (choices: readonly unknown[] | undefined): boolean => (choices?.length ?? 0) > 0;
  const has: [AppControl, boolean][] = [
    ['model', offers(agent?.models) && canSetOption(session, agent, 'model')],
    ['effort', offers(agent?.efforts) && canSetOption(session, agent, 'effort')],
    ['speed', offers(agent?.speeds) && canSetOption(session, agent, 'speed')],
    ['permissions', offers(agent?.permission_modes) && canSetOption(session, agent, 'permission_mode')],
    ['rename', canRename(agent, deviceOnline)],
    ['resume', deviceOnline && agent?.capabilities.includes('past_sessions') === true],
  ];
  return has.filter(([, isThere]) => isThere).map(([control]) => control);
}

export function useAppCommands({
  session,
  agent,
  deviceOnline,
  fieldRef,
  onStartLike,
  canLeave,
}: Options): AppCommands {
  const pickersRef = useRef<PickersHandle>(null);
  const [renaming, setRenaming] = useState<Session | null>(null);

  const can = controlsOf(session, agent, deviceOnline).filter((control) => canLeave || control !== 'resume');
  if (onStartLike) can.push('new');

  const rename = (words: string, onRefused: (reason: string) => void): string | null => {
    const name = trimName(words);
    const check = checkName(name, session.title);
    if (check === 'too-long') return strings.sessions.renameTooLong(NAME_LIMIT);
    if (check === 'empty') return strings.sessions.renameEmpty;
    if (check === 'ok') {
      useSessions
        .getState()
        .rename(session.session_id, name)
        .catch((err: unknown) => onRefused(renameFailure(err)));
    }
    return null;
  };

  const run: AppCommands['run'] = (control, argument, onRefused) => {
    switch (control) {
      case 'model':
      case 'effort':
      case 'speed':
      case 'permissions':
        pickersRef.current?.open(control, fieldRef.current);
        return null;
      case 'rename':
        if (argument !== undefined) return rename(argument, onRefused);
        setRenaming(session);
        return null;
      case 'new':
        onStartLike?.();
        return null;
    }
  };

  return { can, run, pickersRef, renaming, onRenamed: () => setRenaming(null) };
}
