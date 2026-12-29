import { useMemo, useState } from 'react';
import { BreakablePath } from '../../../components/BreakablePath';
import { Button } from '../../../components/Button';
import { Loading } from '../../../components/Loading';
import { Modal } from '../../../components/Modal';
import { Segmented } from '../../../components/Segmented';
import { strings } from '../../../strings';
import type { FilePath } from '../filePath';
import { MarkdownText } from '../MarkdownText';
import { useCopied } from '../useCopied';
import { OpensFiles } from './opensFiles';
import { PictureShown } from './PictureShown';
import { lineOf, readsAsMarkdown, textIn } from './shownText';
import { SourceText } from './SourceText';
import { TextEnd } from './TextEnd';
import { useReadFile, type Refusal } from './useReadFile';
import './filePreview.css';

interface Props {
  sessionId: string;
  file: FilePath;
  /** Whether the session's computer shows files (`Device.files`). */
  offered: boolean;
  onClose: () => void;
}

/** A file of the session's computer, in the app (A77). */
export function FilePreview({ sessionId, file, offered, onClose }: Props) {
  const line = lineOf(file.line);
  const { reading, again, goOn } = useReadFile(sessionId, file.path, line, offered);
  const read = reading.state === 'read' ? reading.file : null;
  const halt = reading.state === 'read' ? reading.halt : null;
  const text = useMemo(() => (read?.kind === 'text' ? textIn(read.bytes) : null), [read]);
  const formats = read !== null && text !== null && readsAsMarkdown(read.path, text);
  // A line that was named is a line of the source.
  const [asSource, setAsSource] = useState(file.line !== '');
  const [copied, copy] = useCopied();
  const path = read?.path ?? file.path;
  return (
    <Modal
      open
      onClose={onClose}
      title={file.path.split(/[\\/]/).at(-1)}
      width={920}
      showClose
      footer={
        <>
          {formats ? <Views asSource={asSource} onChange={setAsSource} /> : null}
          <Button onClick={() => copy(path)} widest={strings.bar.copyPath}>
            {copied ? strings.common.copied : strings.bar.copyPath}
          </Button>
        </>
      }
    >
      <p className="file-place">
        <BreakablePath path={path} />
      </p>
      {reading.state === 'reading' ? <Loading progress={reading.progress} /> : null}
      {reading.state === 'refused' ? <Refused why={reading.why} again={again} /> : null}
      {read?.kind === 'other' ? <Said words={strings.files.otherKind} /> : null}
      {read?.kind === 'image' ? <PictureShown bytes={read.bytes} mime={read.mime} name={path} /> : null}
      {text === '' ? <Said words={strings.files.empty} /> : null}
      {text ? (
        formats && !asSource ? (
          // Its own files are named from where it lies, which nobody here knows: they copy.
          <OpensFiles value={null}>
            <MarkdownText text={text} />
          </OpensFiles>
        ) : (
          <SourceText text={text} line={line} />
        )
      ) : null}
      {halt ? <Refused why={halt} again={again} /> : null}
      {read?.next != null && !halt ? <TextEnd goOn={goOn} /> : null}
    </Modal>
  );
}

function Views({ asSource, onChange }: { asSource: boolean; onChange: (asSource: boolean) => void }) {
  return (
    <Segmented
      ariaLabel={strings.files.view}
      value={asSource ? 'source' : 'formatted'}
      options={[
        { value: 'formatted', label: strings.files.formatted },
        { value: 'source', label: strings.files.source },
      ]}
      onChange={(view) => onChange(view === 'source')}
    />
  );
}

function Refused({ why, again }: { why: Refusal; again: () => void }) {
  return <Said words={why.words} again={why.mayChange ? again : undefined} />;
}

function Said({ words, again }: { words: string; again?: () => void }) {
  return (
    <div className="file-said" role="status">
      <p className="hint">{words}</p>
      {again ? <Button onClick={again}>{strings.files.again}</Button> : null}
    </div>
  );
}
