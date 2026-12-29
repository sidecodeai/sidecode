import type { HTMLAttributes, ReactNode } from 'react';
import { ContextMenu, type ContextMenuItem } from '../../components/ContextMenu';
import { useContextMenu } from '../../components/useContextMenu';
import { sessionTitle, strings } from '../../strings';
import type { Session } from '../../protocol/types';

interface Actions {
  /** A55: absent where the device cannot rename the session. */
  onRename?: (session: Session) => void;
  /** A39, A61: absent for a session that cannot be closed from here. */
  onClose?: () => void;
}

interface SessionMenu {
  /** Whether anything is in it. Without that the row has no menu, and the browser's own is left alone. */
  offered: boolean;
  /** For the row's element: a right-click opens the menu, and so does the menu key on the focused row. */
  triggerProps: HTMLAttributes<HTMLElement>;
  /** For the row's More, which opens the same menu beside itself. */
  openFrom: (button: HTMLElement) => void;
  /** Whether it is open, however it was opened. */
  open: boolean;
  /** The menu while it is open, for the row to draw inside itself. */
  menu: ReactNode;
}

/**
 * What can be done with a session from its row: Rename and Close, in the words
 * of the "…" of its conversation. It is one menu in every list, whether More, a
 * right-click or a long press opens it.
 */
export function useSessionMenu(session: Session, { onRename, onClose }: Actions): SessionMenu {
  const items: ContextMenuItem[] = [];
  if (onRename) {
    items.push({ id: 'rename', label: strings.bar.rename, onSelect: () => onRename(session) });
  }
  if (onClose) {
    items.push({ id: 'close', label: strings.bar.close, danger: true, onSelect: onClose });
  }

  const offered = items.length > 0;
  const { at, anchor, close, openFrom, triggerProps } = useContextMenu(offered);
  const menu =
    at && anchor ? (
      <ContextMenu
        at={at}
        anchor={anchor}
        label={sessionTitle(session)}
        items={items}
        onClose={close}
      />
    ) : null;
  return { offered, triggerProps, openFrom, open: menu !== null, menu };
}
