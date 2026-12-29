import type { ReactNode } from 'react';
import type { HeaderView, View } from './useHeaderView';

interface Props {
  opens: View;
  header: HeaderView;
  panelId: string;
  /** Its name, where it has no words. */
  label?: string;
  children: ReactNode;
}

/** One cell of the header's capsule: a button that opens a panel under it, and closes it again. */
export function ControlCell({ opens, header, panelId, label, children }: Props) {
  const open = header.view === opens;
  return (
    <button
      type="button"
      className="chat-cell"
      data-opens={opens}
      title={label}
      aria-label={label}
      aria-haspopup={opens === 'menu' ? 'menu' : 'dialog'}
      aria-expanded={open}
      aria-controls={open ? panelId : undefined}
      onClick={() => header.press(opens)}
    >
      {children}
    </button>
  );
}
