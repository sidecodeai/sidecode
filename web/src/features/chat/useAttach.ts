import { useCallback, useEffect } from 'react';
import { draftOf, useDrafts } from '../../stores/drafts';
import { atHand, isAtHand, placeOf, toBase64, tooLarge, tooMany, type DraftFile } from './attachments';

/** Adds files to a draft, and says so where some had no room. Returns those that are in it, from the first on. */
function add(draftKey: string, files: DraftFile[], problems: string[]): DraftFile[] {
  const { addAttachments, drafts } = useDrafts.getState();
  const there = drafts[draftKey]?.attachments ?? [];
  const dropped = addAttachments(draftKey, files);
  if (dropped > 0) problems.push(tooMany(there, files));
  return files.slice(0, files.length - dropped);
}

/**
 * Reads files that will travel inside their message. Each has its place in the draft from this moment on
 * and is read on its own, so that a slow one holds up no other. By the time it has been read the person may
 * have taken it out or signed out, and the draft alone knows whether there still is a place for it.
 */
function readInto(draftKey: string, files: File[], problems: string[]): void {
  const { fileRead, fileFailed } = useDrafts.getState();
  problems.push(...files.map(tooLarge).filter((problem) => problem !== null));
  const taken = files.filter((file) => tooLarge(file) === null);
  const places = taken.map(placeOf);
  add(draftKey, places, problems).forEach((_, i) => {
    const place = places[i]!;
    void toBase64(taken[i]!).then(
      (data) => fileRead(draftKey, place, data),
      () => fileFailed(draftKey, place),
    );
  });
}

/** Takes the files out of a draft that wait to be brought ahead of their message. */
function takeOut(draftKey: string): File[] {
  const { attachments } = draftOf(draftKey)(useDrafts.getState());
  for (let i = attachments.length - 1; i >= 0; i -= 1) {
    if (isAtHand(attachments[i]!)) useDrafts.getState().removeAttachment(draftKey, i);
  }
  return attachments.filter(isAtHand).map(({ file }) => file);
}

/**
 * Takes files that were picked or pasted into a draft, and says which of them it does not take.
 *
 * `takesAny` says whether the draft's computer takes a file of any size (A78); such a file stays where it is
 * until the message is sent. Any other computer takes them inside the message, so they are read right away,
 * and so are those of a draft that moves from the first kind to the second, as a new session's may. While it
 * is not known (undefined), nothing moves.
 */
export function useAttach(
  draftKey: string,
  takesAny: boolean | undefined,
  onProblems: (messages: string[]) => void,
): (files: File[]) => void {
  const attach = useCallback(
    (files: File[]) => {
      const problems: string[] = [];
      if (takesAny) add(draftKey, files.map(atHand), problems);
      else readInto(draftKey, files, problems);
      if (problems.length > 0) onProblems(problems);
    },
    [draftKey, takesAny, onProblems],
  );
  useEffect(() => {
    if (takesAny !== false) return;
    const files = takeOut(draftKey);
    if (files.length > 0) attach(files);
  }, [draftKey, takesAny, attach]);
  return attach;
}
