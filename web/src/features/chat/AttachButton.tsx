import { useRef } from 'react';
import { Plus } from 'lucide-react';
import { strings } from '../../strings';

/** The plus at the head of a composer: files from this computer, through the browser's own dialog. */
export function AttachButton({
  disabled,
  onFiles,
}: {
  disabled: boolean;
  onFiles: (files: File[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        multiple
        className="sr-only"
        // The button is what opens it; the input itself is no stop for the keyboard.
        tabIndex={-1}
        aria-label={strings.compose.attach}
        disabled={disabled}
        onChange={(e) => {
          onFiles([...(e.target.files ?? [])]);
          e.target.value = '';
        }}
      />
      <button
        type="button"
        className="icon-btn"
        aria-label={strings.compose.attach}
        disabled={disabled}
        onClick={() => input.current?.click()}
      >
        <Plus aria-hidden />
      </button>
    </>
  );
}
