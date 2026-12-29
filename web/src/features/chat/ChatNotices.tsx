import { strings } from '../../strings';
import { useConnection } from '../../stores/connection';
import type { SessionResume } from '../../protocol/types';
import { DockNotice } from './DockNotice';
import { ResumeNotice } from './ResumeNotice';

interface Props {
  /** A35, §8 rule 17: a session whose `resume` is set says so, until it is gone. */
  resume: SessionResume | null | undefined;
  onResumeSet: (at: number) => Promise<void>;
  onResumeCancel: () => void;
  /** Why something the page asked for failed, or null. */
  error: string | null;
  onDismissError: () => void;
  /** Whether a message was sent that the device never confirmed. */
  unconfirmed: boolean;
  onRetryUnconfirmed: () => void;
  onDismissUnconfirmed: () => void;
}

/** What the page has to say over the composer, a strip each. */
export function ChatNotices({
  resume,
  onResumeSet,
  onResumeCancel,
  error,
  onDismissError,
  unconfirmed,
  onRetryUnconfirmed,
  onDismissUnconfirmed,
}: Props) {
  const lost = useConnection((s) => s.lostSince !== null);
  return (
    <>
      {/* The dock grows upwards, so the topmost of them moves none of the others. */}
      {lost ? <DockNotice tone="reconnecting">{strings.connection.offline}</DockNotice> : null}

      {resume ? <ResumeNotice resume={resume} onSet={onResumeSet} onCancel={onResumeCancel} /> : null}

      {error === null ? null : (
        <DockNotice
          tone="failure"
          className="action-error"
          actions={
            <button type="button" className="dock-btn quiet" onClick={onDismissError}>
              {strings.common.dismiss}
            </button>
          }
        >
          {error}
        </DockNotice>
      )}

      {unconfirmed ? (
        <DockNotice
          tone="failure"
          actions={
            <>
              <button type="button" className="dock-btn" onClick={onRetryUnconfirmed}>
                {strings.common.retry}
              </button>
              <button type="button" className="dock-btn quiet" onClick={onDismissUnconfirmed}>
                {strings.common.dismiss}
              </button>
            </>
          }
        >
          <strong>{strings.composer.deliveryUnconfirmed}</strong> {strings.composer.deliveryUnconfirmedBody}
        </DockNotice>
      ) : null}
    </>
  );
}
