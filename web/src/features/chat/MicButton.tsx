import { Mic } from 'lucide-react';
import { strings } from '../../strings';
import type { ComposerVoice } from './useComposerVoice';
import { usePlaceGuard } from './usePressGuard';

/**
 * The microphone, and until its words are in the field the way back out of them, in
 * one place. Each turns up under the finger that pressed the other, so a double click
 * counts once: it neither cancels the dictation it started nor starts one over by
 * cancelling.
 */
export function MicButton({ voice, disabled }: { voice: ComposerVoice; disabled: boolean }) {
  const takesPress = usePlaceGuard();

  if (voice.canCancel) {
    return (
      <button
        type="button"
        className="composer-cancel"
        // A queued message being edited has a Cancel of its own over the field.
        aria-label={strings.a11y.choice(strings.common.cancel, strings.compose.dictate)}
        onClick={() => {
          if (takesPress('cancel')) voice.cancel();
        }}
      >
        {strings.common.cancel}
      </button>
    );
  }
  return (
    <button
      type="button"
      className="icon-btn"
      aria-label={strings.compose.dictate}
      disabled={disabled || !voice.canStart}
      onClick={() => {
        if (takesPress('microphone')) voice.start();
      }}
    >
      <Mic aria-hidden />
    </button>
  );
}
