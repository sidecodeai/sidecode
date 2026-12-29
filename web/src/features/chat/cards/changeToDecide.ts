/**
 * The change of a request as its card draws it, and what the cards of its files leave out. A person
 * decides by it, so whatever nothing else on the card says is said over them.
 */
import { tildePath } from '../../../lib/format';
import { stepObject } from '../../../lib/steps';
import type { DiffInfo } from '../../../protocol/types';
import { askedChange, type AskedChange, type ChangedFile } from '../blocks/changedFiles';
import type { LineCount } from '../blocks/patchLines';
import type { ApprovalAsk } from './approvalAsk';

export interface ChangeToDecide extends AskedChange {
  /** The whole path, where its card has no more than the file's name and the request has not said it. */
  path: string | null;
  /** How much it changes in all, where neither a file's card nor the line under the title says it. */
  count: LineCount | null;
}

/** `sent` is the device's own change, which has a path even where it came without a patch: an empty file's. */
export function changeToDecide(ask: ApprovalAsk, sent: DiffInfo | undefined): ChangeToDecide | null {
  const diff = ask.diff ?? sent;
  if (!diff) return null;
  const { files, unread } = askedChange(diff, ask.others);
  // Under the title stands how many files it is to and how much of them, not the path of the first.
  const isCounted = ask.diff !== null && ask.others > 0;
  const asked = isCounted ? ask.object : (ask.full ?? ask.object);
  return {
    files,
    path: unsaidPath(tildePath((sent ?? diff).path), files, asked),
    count: isCounted || files.length === 1 ? null : diff,
    unread,
  };
}

/** The card of one among several files has its folder, and so has one that stands for others. */
function unsaidPath(path: string, files: ChangedFile[], asked: string): string | null {
  if (files.length > 1 || files.some(({ folder, others }) => folder !== '' || others > 0)) return null;
  const headed = files.length === 0 ? '' : stepObject('edit', path);
  return path === '' || says(headed, path) || says(asked, path) ? null : path;
}

/** A path the device begins at the folder of the session is the end of the whole one. */
const says = (said: string, path: string): boolean => said === path || said.endsWith(`/${path}`);
