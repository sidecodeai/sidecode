import { useId, type KeyboardEvent, type Ref } from 'react';
import { SuggestedReply } from './SuggestedReply';
import type { useImeGuard } from './useImeGuard';
import type { InputHistory } from './useInputHistory';

/** A list over the field, which its keys drive while it is open. The field keeps the focus. */
export interface FieldList {
  listId: string;
  /** The row the keys are on; none while there is none to choose. */
  activeId: string | undefined;
  /** True when the key was the list's. */
  onKeyDown: (e: KeyboardEvent<HTMLTextAreaElement>) => boolean;
}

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
  /** What a slash opens over it, the commands or the past sessions. */
  list?: FieldList;
  /** Up and Down walk through what was sent; true when the key was used for that. */
  onHistoryKey?: InputHistory['onKeyDown'];
  /** A83: a reply that stands in the empty field in the placeholder's place, and what taking it does. */
  suggestion?: { text: string; onTake: () => void } | null;
  /** A pointer went down on the field, unless it is disabled: the person reaches for the words. */
  onReach: () => void;
  onEdit: (text: string) => void;
  /** Files were pasted; without it a paste is only ever words. */
  onFiles: ((files: File[]) => void) | null;
  /** Enter, once it is certain that it is not an input method's. */
  onSubmit: () => void;
}

/** Tab, or the right arrow, pressed by itself; one still held was pressed for something else. */
const takesSuggestion = (e: KeyboardEvent): boolean =>
  (e.key === 'Tab' || e.key === 'ArrowRight') &&
  !(e.shiftKey || e.ctrlKey || e.altKey || e.metaKey || e.repeat);

/** The composer's field: Enter sends, Shift+Enter starts a line, and an input method keeps its own keys. */
export function ComposerField({
  ref,
  label,
  text,
  placeholder,
  disabled = false,
  readOnly,
  ime,
  list,
  onHistoryKey,
  suggestion = null,
  onReach,
  onEdit,
  onFiles,
  onSubmit,
}: Props) {
  const open = list?.activeId !== undefined;
  const hintId = useId();

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (ime.ownsKey(e) || list?.onKeyDown(e) || onHistoryKey?.(e)) return;
    if (suggestion && takesSuggestion(e)) {
      e.preventDefault();
      suggestion.onTake();
      return;
    }
    if (e.key !== 'Enter' || e.shiftKey) return;
    e.preventDefault();
    // A key still held was pressed for something else, the page that has just opened maybe.
    if (!e.repeat) ime.sendUnlessComposing(onSubmit);
  };

  return (
    <>
      {/* All of its cell is the field's to be pressed, not its one line of words alone. */}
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
          placeholder={suggestion ? '' : placeholder}
          disabled={disabled}
          readOnly={readOnly}
          aria-label={label}
          aria-describedby={suggestion ? hintId : undefined}
          aria-expanded={list ? open : undefined}
          aria-controls={open ? list?.listId : undefined}
          aria-activedescendant={list?.activeId}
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
      {suggestion ? <SuggestedReply text={suggestion.text} hintId={hintId} onTake={suggestion.onTake} /> : null}
    </>
  );
}
