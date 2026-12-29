import { useCallback } from 'react';
import { strings } from '../../strings';
import { useDrafts } from '../../stores/drafts';
import { MAX_ATTACHMENTS, placeOf, toBase64, tooLarge } from './attachments';

/**
 * Takes files that were picked or pasted into a draft, and says which of them it
 * does not take. Each of the others has its place there from this moment on and
 * is read on its own, so that a slow one holds up no other. By the time it has
 * been read the person may have taken it out or signed out, and the draft alone
 * knows whether there still is a place for it.
 */
export function useAttach(
  draftKey: string,
  onProblems: (messages: string[]) => void,
): (files: File[]) => void {
  return useCallback(
    (files) => {
      const { addAttachments, fileRead, fileFailed } = useDrafts.getState();
      const problems = files.map(tooLarge).filter((problem) => problem !== null);
      const taken = files.filter((file) => tooLarge(file) === null);
      const places = taken.map(placeOf);
      const dropped = addAttachments(draftKey, places);
      if (dropped > 0) problems.push(strings.composer.attachTooMany(MAX_ATTACHMENTS));
      if (problems.length > 0) onProblems(problems);

      places.slice(0, places.length - dropped).forEach((place, i) => {
        void toBase64(taken[i]!).then(
          (data) => fileRead(draftKey, place, data),
          () => fileFailed(draftKey, place),
        );
      });
    },
    [draftKey, onProblems],
  );
}
