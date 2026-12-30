import type { KeyboardEvent, Ref } from 'react';
import type { CommandPanel } from './useCommandPanel';
import type { useImeGuard } from './useImeGuard';
import type { InputHistory } from './useInputHistory';

interface Props {
  ref: Ref<HTMLTextAreaElement>;
  /** What the field is called, whatever its placeholder says at the moment. */
  label: string;
  text: string;
  placeholder: string;
  disabled?: boolean;
  /** The words are on their way out and hold still until the answer comes. */
  readOnly: boolean;
  ime: ReturnType<typeof useImeGuard>;
  /** The command panel over the field, which its keys drive while it is open. */
  panel?: Pick<CommandPanel, 'rows' | 'highlight' | 'listId' | 'optionId' | 'onKeyDown'>;
  /** Up and Down walk through what was sent; true when the key was used for that. */
  onHistoryKey?: InputHistory['onKeyDown'];
  /** A pointer went down on the field, unless it is disabled: the person reaches for the words. */
  onReach: () => void;
  onEdit: (text: string) => void;
  /** Files were pasted; without it a paste is only ever words. */
  onFiles: ((files: File[]) => void) | null;
  /** Enter, once it is certain that it is not an input method's. */
  onSubmit: () => void;
}

/** The composer's field: Enter sends, Shift+Enter starts a line, and an input method keeps its own keys. */
export function ComposerField({
  ref,
  label,
  text,
  placeholder,
  disabled = false,
  readOnly,
  ime,
  panel,
  onHistoryKey,
  onReach,
  onEdit,
  onFiles,
  onSubmit,
}: Props) {
  const open = panel !== undefined && panel.rows.length > 0;

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (ime.ownsKey(e) || panel?.onKeyDown(e) || onHistoryKey?.(e)) return;
    if (e.key !== 'Enter' || e.shiftKey) return;
    e.preventDefault();
    // A key still held was pressed for something else, the page that has just opened maybe.
    if (!e.repeat) ime.sendUnlessComposing(onSubmit);
  };

  return (
    // All of its cell is the field's to be pressed, not its one line of words alone.
    <label
      className="composer-field"
      onPointerDown={disabled ? undefined : onReach}
      onMouseDown={(e) => {
        // Beside the words a press would first take the focus away, and the keys of a phone.
        if (e.target === e.currentTarget) e.preventDefault();
      }}
    >
      <textarea
        ref={ref}
        className="composer-input"
        rows={1}
        value={text}
        placeholder={placeholder}
        disabled={disabled}
        readOnly={readOnly}
        aria-label={label}
        aria-expanded={panel ? open : undefined}
        aria-controls={open ? panel.listId : undefined}
        aria-activedescendant={open ? panel.optionId(panel.highlight) : undefined}
        onCompositionStart={ime.onCompositionStart}
        onCompositionEnd={ime.onCompositionEnd}
        onChange={(e) => onEdit(e.target.value)}
        onPaste={(e) => {
          const files = onFiles ? [...e.clipboardData.files] : [];
          if (files.length === 0) return;
          e.preventDefault();
          onFiles?.(files);
        }}
        onKeyDown={onKeyDown}
      />
    </label>
  );
}
