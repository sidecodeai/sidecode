/**
 * What the composer has to say, over its field and inside the glass: what went
 * wrong, what a dictation is doing, that the field holds a queued message. A line
 * is there only while there is something to say, and with none this is nothing.
 */
import { WholeSentence } from '../../components/WholeSentence';
import { strings } from '../../strings';
import { ComposerNote, NoteButton } from './ComposerNote';
import { MicHeldNotice } from './MicHeldNotice';
import type { ComposerVoice } from './useComposerVoice';

interface Props {
  /** What went wrong, one sentence each (`useComposerErrors`). */
  errors: readonly string[];
  onDismissErrors: () => void;
  voice: ComposerVoice;
  /** Why this terminal's session cannot be driven from here, when the device can say. */
  hint: string | null;
}

export function ComposerNotices({ errors, onDismissErrors, voice, hint }: Props) {
  return (
    <>
      {errors.length > 0 ? (
        <ComposerNote
          tone="bad"
          role="alert"
          actions={<NoteButton onClick={onDismissErrors}>{strings.common.dismiss}</NoteButton>}
        >
          {errors.map((message) => (
            <p key={message}>{message}</p>
          ))}
        </ComposerNote>
      ) : null}
      {voice.micHeld ? <MicHeldNotice onClose={voice.closeMicHeld} /> : null}
      {voice.notice ? (
        <ComposerNote
          tone="bad"
          role="alert"
          actions={<NoteButton onClick={voice.dismissNotice}>{strings.common.dismiss}</NoteButton>}
        >
          {voice.notice.message}
        </ComposerNote>
      ) : null}
      {hint === null ? null : (
        <ComposerNote role="note">
          <WholeSentence text={hint} />
        </ComposerNote>
      )}
      {voice.status === null ? null : (
        <ComposerNote role="status" className="voice-status">
          {voice.status}
        </ComposerNote>
      )}
      {voice.polished ? (
        <ComposerNote
          className="polish-note"
          actions={<NoteButton onClick={voice.undoPolish}>{strings.voice.undo}</NoteButton>}
        >
          {strings.voice.polished}
        </ComposerNote>
      ) : null}
      {voice.polishFailed ? (
        <ComposerNote role="status" className="polish-note">
          {strings.voice.polishFailed}
        </ComposerNote>
      ) : null}
    </>
  );
}
