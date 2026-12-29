/**
 * The panel of a context menu, drawn like every other menu (`popover.css`) and
 * keyboard-complete as a menu owes it: the first item has focus, the arrow keys
 * and Home and End move between items, Enter or Space takes one, and Escape, an
 * outside click, Tab, a resize or a scroll of the page or of anything that holds
 * the row closes it. A pane beside the row that scrolls on its own, a transcript
 * following its tail, leaves the menu where it is. A menu closed from the
 * keyboard hands focus back to where it was. `useContextMenu` is what opens it.
 */
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, type KeyboardEvent } from 'react';
import { createPortal } from 'react-dom';
import { cx } from '../lib/cx';
import { focusFirstItem, moveMenuFocus } from './menuKeys';
import { placementAt, placementFor, visibleWindow, type Placement, type Point } from './popoverPlacement';
import { usePagePress } from './usePagePress';
import './popover.css';

export interface ContextMenuItem {
  id: string;
  label: string;
  /** What cannot be taken back: in its own colour, and under a rule where anything stands over it. */
  danger?: boolean;
  /**
   * Runs once the menu is closed and focus is back on the row, so a dialog it
   * opens finds it there.
   */
  onSelect: () => void;
}

interface ContextMenuProps {
  /** The corner the menu opens at, in viewport coordinates, or the button that opened it. */
  at: Point | HTMLElement;
  /** The row the menu was opened on: what it is anchored to while it is open. */
  anchor: HTMLElement;
  /** What the menu is of: its accessible name. */
  label: string;
  items: ContextMenuItem[];
  onClose: () => void;
}

/**
 * A menu that a button opened goes under it, or over it where the window ends,
 * from its leading edge. It never lies on the button: a second press there is to
 * close the menu, and would take the item that lay in its place.
 */
function placeOf(at: Point | HTMLElement, panel: DOMRect): Placement {
  return at instanceof HTMLElement
    ? placementFor(at.getBoundingClientRect(), panel, visibleWindow(), 'start', 'bottom')
    : placementAt(at, panel, visibleWindow());
}

export function ContextMenu({ at, anchor, label, items, onClose }: ContextMenuProps) {
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  // The panel is a portal on the body, so it is placed against the viewport
  // before the browser paints, the way a popover is.
  useLayoutEffect(() => {
    const el = panel.current;
    if (!el) return;
    const place = placeOf(at, el.getBoundingClientRect());
    el.style.left = `${place.left}px`;
    el.style.top = place.top === null ? '' : `${place.top}px`;
    el.style.bottom = place.bottom === null ? '' : `${place.bottom}px`;
  }, [at]);

  // Where focus was is kept once: a development double run of this effect
  // would otherwise take the menu's own first item for it.
  useEffect(() => {
    opener.current ??=
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    focusFirstItem(panel.current);
  }, []);

  const dismiss = useCallback(
    (returnFocus: boolean) => {
      onClose();
      if (returnFocus) opener.current?.focus({ preventScroll: true });
    },
    [onClose],
  );

  usePagePress(true, ({ target }) => {
    if (!panel.current?.contains(target as Node)) onClose();
  });

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent): void => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      dismiss(true);
    };
    // The row has moved when the page scrolls or anything that holds it does,
    // and the menu with it goes. Any other scroll is another pane's own.
    const onScroll = (e: Event): void => {
      const target = e.target;
      // The window itself is the target of a scroll dispatched at it; the page's
      // own scroll is the document's, which holds the row like any ancestor.
      if (target === e.currentTarget || (target instanceof Node && target.contains(anchor))) {
        onClose();
      }
    };
    const onAway = (): void => onClose();
    document.addEventListener('keydown', onKey);
    // Capture, since a scroll does not bubble.
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onAway);
    window.addEventListener('blur', onAway);
    return () => {
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onAway);
      window.removeEventListener('blur', onAway);
    };
  }, [anchor, onClose, dismiss]);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>): void => {
    if (e.key !== 'Tab') {
      moveMenuFocus(e, panel.current);
      return;
    }
    // A menu is not a tab stop: leaving it closes it, where focus was.
    e.preventDefault();
    dismiss(true);
  };

  return createPortal(
    <div
      className="popover-panel"
      ref={panel}
      onKeyDown={onKeyDown}
      // The browser's own menu has no business over ours.
      onContextMenu={(e) => e.preventDefault()}
    >
      <ul className="menu" role="menu" aria-label={label}>
        {items.map((item, i) => (
          <Fragment key={item.id}>
            {item.danger && i > 0 ? <li role="separator" className="menu-rule" /> : null}
            <li role="none">
              <button
                type="button"
                role="menuitem"
                className={cx('menu-item', item.danger && 'danger-text')}
                onClick={() => {
                  dismiss(true);
                  item.onSelect();
                }}
              >
                <span className="menu-label">{item.label}</span>
              </button>
            </li>
          </Fragment>
        ))}
      </ul>
    </div>,
    document.body,
  );
}
