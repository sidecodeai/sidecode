import { useCallback, useState, type ReactNode } from 'react';
import type { FilePath } from '../filePath';
import { FilePreview } from './FilePreview';
import { OpensFiles } from './opensFiles';

interface Props {
  sessionId: string;
  /** Whether the session's computer shows files (`Device.files`). */
  offered: boolean;
  children: ReactNode;
}

/** Around a conversation, whose file names then show the file on a press (A77). */
export function ShowsFiles({ sessionId, offered, children }: Props) {
  const [shown, setShown] = useState<{ of: string; file: FilePath } | null>(null);
  const open = useCallback((file: FilePath) => setShown({ of: sessionId, file }), [sessionId]);
  return (
    <OpensFiles value={open}>
      {children}
      {shown?.of === sessionId ? (
        <FilePreview sessionId={sessionId} file={shown.file} offered={offered} onClose={() => setShown(null)} />
      ) : null}
    </OpensFiles>
  );
}
