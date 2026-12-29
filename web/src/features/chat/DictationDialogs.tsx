/**
 * What `useComposerVoice` has to ask first: the permissions dictation and polish
 * wait for (A65). Each opens over the composer the microphone was pressed in and
 * leaves it as it was.
 */
import { DictationConsent } from '../consent/DictationConsent';
import { PolishConsent } from '../consent/PolishConsent';
import type { DictationAsks } from './useComposerVoice';

export function DictationDialogs({ asks }: { asks: DictationAsks }) {
  const { dictation, polish } = asks;
  return (
    <>
      <DictationConsent
        open={dictation.open}
        onClose={dictation.close}
        onAgreed={dictation.onAgreed}
      />
      <PolishConsent
        open={polish.open}
        onClose={polish.close}
        onAgreed={polish.onAgreed}
        onDeclined={polish.onDeclined}
      />
    </>
  );
}
