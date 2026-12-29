/**
 * The "…" at the end of a row, and the menu it opens. The row is its parent
 * element: the glyph is faint until the pointer or the keyboard is on the row.
 */
import { useEffect, useRef, type KeyboardEvent, type ReactNode } from 'react';
import { Ellipsis } from 'lucide-react';
import { strings } from '../strings';
import { focusFirstItem, moveMenuFocus } from './menuKeys';
import { Popover } from './Popover';
import './rowMenu.css';

export function RowMenu({ children }: { children: (close: () => void) => ReactNode }) {
  return (
    <Popover
      chevron={false}
      ariaLabel={strings.a11y.openMenu}
      align="end"
      className="row-menu"
      triggerClassName="row-menu-trigger"
      label={<Ellipsis size={16} aria-hidden />}
    >
      {(close) => <Keys onLeave={close}>{children(close)}</Keys>}
    </Popover>
  );
}

/** A menu as the keyboard expects one (`menuKeys.ts`). Tab leaves it, back on the row's "…". */
function Keys({ onLeave, children }: { onLeave: () => void; children: ReactNode }) {
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => focusFirstItem(menu.current), []);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>): void => {
    if (e.key !== 'Tab') {
      moveMenuFocus(e, menu.current);
      return;
    }
    e.preventDefault();
    onLeave();
  };

  return (
    <div ref={menu} onKeyDown={onKeyDown}>
      {children}
    </div>
  );
}
