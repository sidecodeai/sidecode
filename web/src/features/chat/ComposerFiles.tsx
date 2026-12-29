import { X } from 'lucide-react';
import { FileChip } from '../../components/FileChip';
import { bytes } from '../../lib/format';
import { strings } from '../../strings';
import { isRead, type DraftFile } from './attachments';
import './composerFiles.css';

/**
 * The files a message will carry, one small chip each: its kind, its name, its size, and ×. One that is
 * still being read says so where its size will be, and × gives it up.
 */
export function ComposerFiles({
  files,
  onRemove,
}: {
  files: readonly DraftFile[];
  onRemove: (index: number) => void;
}) {
  if (files.length === 0) return null;
  return (
    <ul className="composer-files">
      {files.map((file, index) => (
        <li key={`${file.name}-${index}`} className="composer-file">
          <FileChip name={file.name} tone="quiet" />
          {isRead(file) ? (
            <span className="composer-file-size">{bytes(file.size)}</span>
          ) : (
            <span className="composer-file-size to-come">{strings.compose.reading}</span>
          )}
          <button
            type="button"
            className="icon-btn"
            aria-label={strings.a11y.choice(strings.common.remove, file.name)}
            onClick={() => onRemove(index)}
          >
            <X size={13} aria-hidden />
          </button>
        </li>
      ))}
    </ul>
  );
}
