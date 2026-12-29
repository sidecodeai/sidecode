import type { DiffInfo } from '../../../protocol/types';
import { ChangedFileCards } from '../blocks/DiffView';
import { inShort } from '../blocks/patchLines';
import type { ApprovalAsk } from './approvalAsk';
import { AskText } from './AskText';
import { changeToDecide } from './changeToDecide';
import { VisiblePath, VisibleText } from './VisibleText';

interface Props {
  ask: ApprovalAsk;
  /** The change as the device sent it. */
  sent: DiffInfo | undefined;
}

/**
 * The change a request would make, a card for every file of it as a step has them, but with nothing
 * hidden in the lines. That the device cut it is for the card of the request to say (`CutNote`).
 */
export function RequestedChange({ ask, sent }: Props) {
  const change = changeToDecide(ask, sent);
  if (change === null) return null;
  const { files, path, count, unread } = change;
  return (
    <>
      {path === null ? null : (
        <p className="ask-object mono" dir="ltr">
          <VisiblePath path={path} />
        </p>
      )}
      {count === null ? null : <p className="ask-object">{inShort(count)}</p>}
      {files.length === 0 ? null : (
        <div className="ask-change">
          <ChangedFileCards files={files} draw={(line) => <VisibleText text={line} />} />
        </div>
      )}
      {unread === '' ? null : (
        <div className="ask-patch squircle">
          <AskText text={unread} />
        </div>
      )}
    </>
  );
}
