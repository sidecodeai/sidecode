import { memo, useId, useRef } from 'react';
import { Ellipsis } from 'lucide-react';
import { AgentDisc } from '../../components/AgentDisc';
import { sessionRing } from '../../components/sessionRing';
import { cx } from '../../lib/cx';
import { baseName, listTime, tildePath } from '../../lib/format';
import type { Device, Session } from '../../protocol/types';
import { useConnection } from '../../stores/connection';
import { keyOf } from '../../stores/sessions';
import { agentLabel, sessionTitle, stateLabel, strings } from '../../strings';
import { DictationRowLabel } from '../voice/DictationRowLabel';
import { activityLine, type ActivityLine } from './activityLine';
import { SessionCloseButton } from './SessionCloseButton';
import { UnseenDot } from './UnseenDot';
import { useCloseSession } from './useCloseSession';
import { useSessionMenu } from './useSessionMenu';
import './sessionLine.css';

interface Props {
  session: Session;
  /** Where it runs. An offline device says nothing about what it last reported. */
  device: Device;
  /** The list's clock, so that every row reads the same one. */
  now: number;
  /** Whether it is the conversation beside the list. */
  selected?: boolean;
  /** A47: whether the row draws the dot of a result nobody has opened yet. */
  unseen: boolean;
  /** Whether the list has room for more on a row: where the session runs, and a Close of its own. */
  full?: boolean;
  /** Which row of how many it is, where the list does not have them all (`SessionRows`). */
  place?: number;
  count?: number;
  onOpen: (session: Session) => void;
  /** A55: present only where the device can rename this session. */
  onRename?: (session: Session) => void;
}

/**
 * One session in a list: its agent's mark in the ring that says how it is, then
 * the title, the project and the time, and under them what it is doing or what
 * it last said. Where anything can be done with the session, a More button at
 * the row's trailing edge, beside the row's own button rather than inside it,
 * opens the menu a right-click opens, and in a list with room Close has a
 * button of its own before it.
 *
 * While a turn runs the second line changes every two seconds. The row is a
 * memo, so only its own session draws it again, and its name is written out
 * rather than read from what it holds, so a screen reader hears the title, the
 * state, where and when, and none of those changes.
 */
export const SessionLine = memo(function SessionLine({
  session,
  device,
  now,
  selected = false,
  unseen,
  full = false,
  place,
  count,
  onOpen,
  onRename,
}: Props) {
  const id = useId();
  const { online } = device;
  const closing = useCloseSession(session, device);
  const { offered, triggerProps, openFrom, open, menu } = useSessionMenu(session, {
    onRename,
    onClose: closing.close,
  });
  const close = full ? closing.close : undefined;
  // How long it has been at work is counted no further than a connection that was lost.
  const lostSince = useConnection((s) => s.lostSince);
  const line = activityLine(session, online, lostSince ?? now);
  const folder = tildePath(session.cwd);
  return (
    <li
      {...triggerProps}
      // `menu-open` while the menu is up, from More or a right-click: focus and
      // the pointer are in the menu's portal then, not on the row.
      className={cx(
        'session-item',
        full && 'full',
        selected && 'active',
        !online && 'offline',
        offered && 'has-more',
        close && 'has-close',
        open && 'menu-open',
      )}
      aria-posinset={place}
      aria-setsize={count}
      // What is open is the row's own, and would go with it (`useRowsInSight`).
      data-held={open || closing.pending || undefined}
    >
      <button
        type="button"
        id={id}
        className="session-item-open squircle"
        title={full ? folder : undefined}
        onClick={() => onOpen(session)}
        aria-current={selected ? 'page' : undefined}
        aria-label={spokenRow(session, online, line, now)}
        // Its own name, then the label of a dictation that runs on, which says itself.
        aria-labelledby={`${id} ${id}-dictation`}
        aria-describedby={unseen ? `${id}-unseen` : undefined}
      >
        <AgentDisc agent={session.agent} ring={sessionRing(session, online)} faded={!online} />
        <span className="session-item-lines">
          <span className="session-item-head">
            <span className="session-item-names">
              <span className="session-item-title">{sessionTitle(session)}</span>
              <span className="session-item-project">{baseName(session.cwd)}</span>
            </span>
            <span className="session-item-time">{listTime(session.updated_at, now)}</span>
          </span>
          <span className="session-item-now">
            <span className={cx('session-item-words', line.lead && 'led')}>
              {line.lead ? (
                <b className="session-item-lead" data-tone={line.lead.tone}>
                  {line.lead.text}
                </b>
              ) : null}
              {line.text}
            </span>
            <span className="session-item-dictation" id={`${id}-dictation`}>
              <DictationRowLabel sessionKey={keyOf(session)} />
            </span>
            {/* A session with nothing to say already says its folder. */}
            {full && line.text !== folder ? (
              <span className="session-item-path">
                <bdi>{folder}</bdi>
              </span>
            ) : null}
            {unseen ? <UnseenDot id={`${id}-unseen`} /> : null}
          </span>
        </span>
      </button>
      {close ? <SessionCloseButton onClose={close} /> : null}
      {offered ? <MoreButton open={open} onOpen={openFrom} /> : null}
      {menu}
      {closing.dialog}
    </li>
  );
});

function spokenRow(session: Session, online: boolean, line: ActivityLine, now: number): string {
  return [
    sessionTitle(session),
    spokenState(session, online, line),
    baseName(session.cwd),
    agentLabel(session.agent),
    listTime(session.updated_at, now),
  ]
    .filter((part) => part !== '')
    .join(', ');
}

/** The state alone, in the row's own words where it has some, never what a running turn is at. */
function spokenState(session: Session, online: boolean, line: ActivityLine): string {
  if (!online) return strings.list.offline;
  if (line.lead) return line.lead.text;
  if (sessionRing(session, online) === 'working') return strings.list.working;
  return outOfQuota(session) ? line.text : stateLabel(session.state);
}

/** How a resting session is, which the word for its state leaves out. */
function outOfQuota(session: Session): boolean {
  const resting = session.state === 'idle' || session.state === 'readonly';
  return Boolean(session.resume) || (resting && session.activity?.kind === 'limit');
}

/**
 * The row's More. A press on it while its menu is open closes the menu, as a
 * press anywhere outside the menu does, and the click that follows must not
 * open it again. Its name is the app's for every row menu, never the title,
 * which the row's own button already says.
 */
function MoreButton({ open, onOpen }: { open: boolean; onOpen: (button: HTMLElement) => void }) {
  const pressedOpen = useRef(false);
  return (
    <button
      type="button"
      className="icon-btn session-item-more"
      aria-label={strings.a11y.openMenu}
      aria-haspopup="menu"
      aria-expanded={open}
      onPointerDown={() => {
        pressedOpen.current = open;
      }}
      onClick={(e) => {
        const closing = pressedOpen.current;
        pressedOpen.current = false;
        if (closing) return;
        // Focus is where the menu hands it back, and Safari gives none to a clicked button.
        e.currentTarget.focus({ preventScroll: true });
        onOpen(e.currentTarget);
      }}
    >
      <Ellipsis size={16} aria-hidden />
    </button>
  );
}
