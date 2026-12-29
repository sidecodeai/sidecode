import { useEffect, useRef, type ReactNode, type RefObject } from 'react';
import { pressedInDialogOver } from '../../../components/dialogPress';
import { useEscapeLayer } from '../../../components/escapeLayer';
import { usePagePress } from '../../../components/usePagePress';
import { useFocusReturn } from '../../../lib/useFocusReturn';
import '../../../components/popover.css';
import './headerPanel.css';

interface Props {
  id: string;
  /** What the panel is, to assistive technology; a menu in it names itself. */
  name?: string;
  /** The capsule and the panel under it: a press in here is not one outside the panel. */
  within: RefObject<HTMLElement | null>;
  /** Puts focus on the button the panel came from: the panel is going with focus still in it. */
  giveFocusBack: () => void;
  onClose: () => void;
  children: ReactNode;
}

/**
 * A sheet of glass under the header's controls, with what one of them opens. Focus goes into it,
 * and Escape and a press outside close it. It stands beside the capsule in the page rather than on
 * the body, so nothing has to place it, and it comes right after the capsule for the keyboard.
 */
export function HeaderPanel({ id, name, within, giveFocusBack, onClose, children }: Props) {
  const panel = useRef<HTMLDivElement>(null);
  useEscapeLayer(true, onClose);
  useFocusReturn(panel, giveFocusBack);

  // A menu has put focus on its first item by now.
  useEffect(() => {
    const el = panel.current;
    if (el && !el.contains(document.activeElement)) el.focus({ preventScroll: true });
  }, []);

  usePagePress(true, (press) => {
    if (within.current?.contains(press.target as Node)) return;
    if (!pressedInDialogOver(within.current, press)) onClose();
  });

  return (
    <div
      id={id}
      ref={panel}
      className="popover-panel header-panel"
      role={name ? 'dialog' : undefined}
      aria-label={name}
      tabIndex={-1}
    >
      {children}
    </div>
  );
}
