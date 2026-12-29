import { bytes } from '../../../lib/format';
import { strings } from '../../../strings';
import { useUploads, type Upload } from '../../../stores/uploads';

/** A78: how far a message's files are on their way to the computer, and the way out of it. */
export function UploadLine({ messageId, upload }: { messageId: string; upload: Upload }) {
  const cancel = useUploads((s) => s.cancel);
  const { received, size } = upload;
  const percent = size === 0 ? 0 : Math.floor((received / size) * 100);
  return (
    <span className="delivery-chip upload-line">
      <span
        role="progressbar"
        aria-label={strings.compose.uploadName}
        aria-valuenow={percent}
        aria-valuetext={words(upload, percent)}
      >
        {words(upload, percent)}
      </span>
      <button
        type="button"
        className="link-btn"
        aria-label={strings.compose.cancelUpload}
        onClick={() => cancel(messageId)}
      >
        {strings.common.cancel}
      </button>
    </span>
  );
}

function words({ received, size, waiting }: Upload, percent: number): string {
  return waiting
    ? strings.compose.uploadWaiting(percent)
    : strings.compose.uploading(percent, bytes(received), bytes(size));
}
