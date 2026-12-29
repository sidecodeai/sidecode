import { useEffect, useRef, type MouseEvent, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';
import { strings } from '../strings';
import { Button } from './Button';
import { useEscapeLayer } from './escapeLayer';
import { FormError } from './Field';
import { holdPage } from './holdPage';
import { keepTabIn } from './keepTabIn';
import './overlay.css';

interface Props {
  open: boolean;
  onClose: () => void;
  title?: string;
  children: ReactNode;
  footer?: ReactNode;
  width?: number;
  showClose?: boolean;
}

export function Modal({ open, onClose, title, children, footer, width = 580, showClose }: Props) {
  const panelRef = useRef<HTMLDivElement>(null);
  useOverlay(open, onClose, panelRef);
  if (!open) return null;
  return (
    <Shade onClose={onClose}>
      <div
        className="modal squircle"
        role="dialog"
        aria-modal="true"
        aria-labelledby={title ? 'rc-modal-title' : undefined}
        style={{ maxWidth: width }}
        ref={panelRef}
      >
        {title ? (
          <div className="modal-head">
            <h2 id="rc-modal-title">{title}</h2>
            {showClose ? (
              <button type="button" className="icon-btn" onClick={onClose} aria-label={strings.common.close}>
                <X size={16} />
              </button>
            ) : null}
          </div>
        ) : null}
        <div className="modal-body scroll-thin">{children}</div>
        {footer ? <div className="modal-foot">{footer}</div> : null}
      </div>
    </Shade>
  );
}

interface ShadeProps {
  onClose: () => void;
  children: ReactNode;
}

/**
 * The shade over the page, with a dialog on it: a press on the shade itself
 * closes the dialog. It is drawn on the body, wherever the dialog was opened
 * from. In place it would only cover what is under that part of the page, and
 * inside a sheet of glass it would be no larger than the sheet.
 */
function Shade({ onClose, children }: ShadeProps) {
  const onMouseDown = (e: MouseEvent<HTMLDivElement>): void => {
    if (e.target !== e.currentTarget) return;
    // A press on nothing takes the focus away, and would do so after the dialog
    // has gone and given it back to what opened it.
    e.preventDefault();
    onClose();
  };
  return createPortal(
    <div className="overlay" onMouseDown={onMouseDown}>
      {children}
    </div>,
    document.body,
  );
}

function useOverlay(
  open: boolean,
  onClose: () => void,
  panelRef: React.RefObject<HTMLDivElement | null>,
): void {
  // Escape reaches the latest `onClose` without re-arming anything: a parent
  // that re-renders hands a new one every time, as an inline arrow does, and an
  // effect that depended on it would be torn down and set up again — focus
  // given back to the opener and then to the first field, in the middle of what
  // the person is typing, an input method's composition included. The effect
  // below runs on open and on close alone.
  useEscapeLayer(open, onClose);

  useEffect(() => {
    const panel = panelRef.current;
    if (!open || !panel) return;
    const previous = document.activeElement as HTMLElement | null;
    const focusable = panel.querySelector<HTMLElement>(
      'input, textarea, select, button:not([disabled]), [tabindex]:not([tabindex="-1"])',
    );
    focusable?.focus();
    const letGo = holdPage();
    const letTabOut = keepTabIn(panel);
    return () => {
      letTabOut();
      letGo();
      previous?.focus?.();
    };
  }, [open, panelRef]);
}

interface ConfirmProps {
  open: boolean;
  title: string;
  /** What is asked: one sentence, or several, each a paragraph of its own. */
  body: string | readonly string[];
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  /** Why the last confirm was refused, in one line under the question. */
  error?: string | null;
  onConfirm: () => void;
  onClose: () => void;
}

export function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel,
  danger,
  busy,
  error = null,
  onConfirm,
  onClose,
}: ConfirmProps) {
  const paragraphs = typeof body === 'string' ? [body] : body;
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      width={440}
      footer={
        <>
          <Button onClick={onClose}>{strings.common.cancel}</Button>
          <Button variant={danger ? 'danger' : 'primary'} onClick={onConfirm} disabled={busy}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="confirm-body">
        {paragraphs.map((sentence) => (
          <p key={sentence} className="hint">
            {sentence}
          </p>
        ))}
        <FormError text={error} />
      </div>
    </Modal>
  );
}
