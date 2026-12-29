/**
 * A66 — a press of the microphone while a voice assistant call holds it says so, over the field,
 * with the way out: Hang up ends the call. It stays until it is closed or Hang up is used, and the
 * next dictation replaces it; it never fades by itself.
 */
import { strings } from '../../strings';
import { hangUp } from '../live/liveCall';
import { liveStrings } from '../live/strings';
import { ComposerNote, NoteButton } from './ComposerNote';

export function MicHeldNotice({ onClose }: { onClose: () => void }) {
  return (
    <ComposerNote
      tone="bad"
      role="alert"
      actions={
        <>
          <NoteButton
            onClick={() => {
              hangUp();
              onClose();
            }}
          >
            {liveStrings.hangUp}
          </NoteButton>
          <NoteButton onClick={onClose}>{strings.common.close}</NoteButton>
        </>
      }
    >
      {strings.voice.callHoldsMic}
    </ComposerNote>
  );
}
