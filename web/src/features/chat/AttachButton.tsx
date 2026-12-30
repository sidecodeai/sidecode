import { useRef } from 'react';
import { Plus } from 'lucide-react';
import { strings } from '../../strings';
import { PlusMenu, type EarlierEntry } from './PlusMenu';

interface Props {
  disabled: boolean;
  /** Takes the files that were picked; null where the agent takes none. */
  onFiles: ((files: File[]) => void) | null;
  /** The way to the earlier messages. With it the plus opens a menu, and without it the files at once. */
  earlier?: EarlierEntry | null;
}

/** The plus at the head of a composer: files from this computer, through the browser's own dialog. */
export function AttachButton({ disabled, onFiles, earlier = null }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const pickFiles = () => input.current?.click();
  return (
    <>
      {onFiles ? (
        <input
          // It outlives the menu and the button, or what is picked meanwhile would come to nobody.
          key="files"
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
      ) : null}
      {earlier ? (
        <PlusMenu disabled={disabled} onFiles={onFiles ? pickFiles : null} earlier={earlier} />
      ) : (
        <button
          type="button"
          className="icon-btn"
          aria-label={strings.compose.attach}
          disabled={disabled}
          onClick={pickFiles}
        >
          <Plus aria-hidden />
        </button>
      )}
    </>
  );
}
