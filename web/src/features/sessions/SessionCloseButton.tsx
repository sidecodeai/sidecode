import { X } from 'lucide-react';
import { strings } from '../../strings';

/**
 * Close on a session's row, in a list with room for it: what the row's menu has
 * under the same name (`useSessionMenu`), one press nearer to a pointer.
 */
export function SessionCloseButton({ onClose }: { onClose: () => void }) {
  return (
    <button
      type="button"
      className="icon-btn session-close"
      title={strings.sessions.close}
      aria-label={strings.sessions.close}
      onClick={onClose}
    >
      <X size={16} aria-hidden />
    </button>
  );
}
