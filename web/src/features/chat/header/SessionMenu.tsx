import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { focusFirstItem, moveMenuFocus } from '../../../components/menuKeys';
import { cx } from '../../../lib/cx';
import { copyText } from '../../../lib/clipboard';
import type { Device, Session } from '../../../protocol/types';
import { useSettings } from '../../../stores/settings';
import { strings } from '../../../strings';
import { SessionFacts } from './SessionFacts';
import './sessionMenu.css';

/** An item that opens something, with what it says at its trailing edge: "1/4". */
export interface MenuEntry {
  label: string;
  value?: string | null;
  onSelect: () => void;
}

interface Props {
  session: Session;
  device: Device | null;
  /** What the menu opens, in order: on a phone the panels the capsule has no room for, then the assistant. */
  entries: MenuEntry[];
  /** Absent while the device cannot rename the session. */
  onRename?: () => void;
  /** Absent for a session that cannot be closed from here. */
  onCloseSession?: () => void;
  /** Tab leaves the menu, which is not a tab stop. */
  onLeave: () => void;
}

/** How long "Copied" stands in for "Copy path". */
const COPIED_MS = 2000;

/**
 * What "…" opens: where the session is, then what can be done with it. A menu as the keyboard
 * expects one (`menuKeys.ts`), and each item that leads somewhere closes it on the way; copying the
 * path and the switch leave it open, since what they did is said in the item itself.
 */
export function SessionMenu({
  session,
  device,
  entries,
  onRename,
  onCloseSession,
  onLeave,
}: Props) {
  const list = useRef<HTMLUListElement>(null);
  const factsId = useId();
  const [copied, setCopied] = useCopied();

  useEffect(() => focusFirstItem(list.current), []);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>): void => {
    if (e.key !== 'Tab') {
      moveMenuFocus(e, list.current);
      return;
    }
    e.preventDefault();
    onLeave();
  };

  const copyPath = async (item: HTMLElement): Promise<void> => {
    await copyText(session.cwd);
    // Where the Clipboard API is missing, copying takes focus away for a moment.
    item.focus({ preventScroll: true });
    setCopied(true);
  };

  return (
    <div className="chat-menu" onKeyDown={onKeyDown}>
      <SessionFacts id={factsId} session={session} device={device} />
      <ul
        className="menu"
        role="menu"
        aria-label={strings.bar.details}
        aria-describedby={factsId}
        ref={list}
      >
        {entries.map((entry) => (
          <Item key={entry.label} {...entry} />
        ))}
        <Item
          label={copied ? strings.common.copied : strings.bar.copyPath}
          onSelect={(item) => void copyPath(item)}
        />
        {onRename ? <Item label={strings.bar.rename} onSelect={onRename} /> : null}
        <EveryStep />
        {onCloseSession ? (
          <>
            <li role="separator" className="chat-menu-rule" />
            <Item label={strings.bar.close} danger onSelect={onCloseSession} />
          </>
        ) : null}
      </ul>
      <span className="sr-only" role="status">
        {copied ? strings.common.copied : null}
      </span>
    </div>
  );
}

interface ItemProps {
  label: string;
  value?: string | null;
  danger?: boolean;
  onSelect: (item: HTMLElement) => void;
}

function Item({ label, value, danger = false, onSelect }: ItemProps) {
  return (
    <li role="none">
      <button
        type="button"
        role="menuitem"
        className={cx('menu-item', danger && 'danger-text')}
        onClick={(e) => onSelect(e.currentTarget)}
      >
        <span className="menu-label">{label}</span>{' '}
        {value ? <span className="chat-menu-value">{value}</span> : null}
      </button>
    </li>
  );
}

/** The timeline's detail, the account's own (A41), as the choice it is here: every step, or not. */
function EveryStep() {
  const detail = useSettings((s) => s.timelineDetail);
  const setDetail = useSettings((s) => s.setTimelineDetail);
  const on = detail === 'detailed';
  return (
    <li role="none">
      <button
        type="button"
        role="menuitemcheckbox"
        aria-checked={on}
        className="menu-item"
        onClick={() => setDetail(on ? 'simple' : 'detailed')}
      >
        <span className="menu-label">{strings.bar.everyStep}</span>
        <span className="chat-menu-switch" aria-hidden />
      </button>
    </li>
  );
}

/** Whether something was copied a moment ago. */
function useCopied(): [boolean, (copied: boolean) => void] {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPIED_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);
  return [copied, setCopied];
}
