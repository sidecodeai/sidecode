import { useState, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { useMedia } from '../../lib/useMedia';
import { useChat, type ChatSession } from '../../stores/chat';
import { inputsOf } from '../../stores/inputHistory';
import { AttachButton } from './AttachButton';
import { EarlierMessages } from './EarlierMessages';
import type { InputHistory } from './useInputHistory';

interface Props {
  /** The conversation's key, and its draft's. */
  sessionKey: string;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  disabled: boolean;
  /** Takes the files that were picked; null where the agent takes none. */
  onFiles: ((files: File[]) => void) | null;
  /** Writes an earlier message into the field. */
  history: InputHistory;
  /** The field is not the person's to fill with one: it is off, or it holds a queued message. */
  taken: boolean;
  /** Words of a dictation are still to be written into it. */
  writing: boolean;
}

/** Whether the list of earlier messages would have anything in it, now or once older pages are read. */
const hasInputs = (chat: ChatSession | undefined): boolean =>
  chat !== undefined && (chat.historyHasMore || inputsOf(chat).length > 0);

/**
 * The plus of a conversation's composer. A touch screen has no Up and Down, so there it leads to the
 * earlier messages as well, also where the agent takes no files.
 */
export function ComposerPlus({ sessionKey, fieldRef, disabled, onFiles, history, taken, writing }: Props) {
  const isTouched = useMedia('(pointer: coarse)');
  const offered = useChat((s) => isTouched && hasInputs(s.sessions[sessionKey])) && !taken;
  const [listed, setListed] = useState(false);

  /** A press on a row fills the field, and the person goes on in it. */
  const fill = (write: () => void): void => {
    // The list gives the focus back as it goes, and a phone brings up its keys only for one that is
    // given within the press: so it is gone before the field has it.
    flushSync(() => {
      write();
      setListed(false);
    });
    const field = fieldRef.current;
    field?.focus();
    field?.setSelectionRange(field.value.length, field.value.length);
  };

  return (
    <>
      {offered || onFiles ? (
        <AttachButton
          disabled={disabled}
          onFiles={onFiles}
          earlier={offered ? { disabled: writing, onOpen: () => setListed(true) } : null}
        />
      ) : null}
      {listed ? (
        <EarlierMessages
          sessionKey={sessionKey}
          onTake={(input) => fill(() => history.take(input))}
          onTakeDraft={() => fill(history.takeDraft)}
          onClose={() => setListed(false)}
        />
      ) : null}
    </>
  );
}
