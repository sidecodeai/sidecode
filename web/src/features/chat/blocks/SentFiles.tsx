import { Paperclip } from 'lucide-react';
import { bytes } from '../../../lib/format';
import type { Attachment } from '../../../protocol/types';

/** How many lines the files of one message take. A message may carry a hundred. */
const LINES = 5;

/** The files that went with a message, a line each: its name, which gives way where there is no room, and its size. */
export function SentFiles({ files }: { files: readonly Attachment[] }) {
  const shown = files.length > LINES ? files.slice(0, LINES - 1) : files;
  const more = files.length - shown.length;
  return (
    <ul className="user-files">
      {shown.map((file, index) => (
        <li key={`${file.name}-${index}`}>
          <Paperclip size={14} aria-hidden />
          <span className="user-file-name" title={file.name}>
            {file.name}
          </span>
          <span className="user-file-size">{bytes(file.size)}</span>
        </li>
      ))}
      {more > 0 ? <li className="user-files-more">+{more}</li> : null}
    </ul>
  );
}
