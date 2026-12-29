import { FileChip } from '../../components/FileChip';
import { useTooltip } from '../../components/useTooltip';
import { cx } from '../../lib/cx';
import { strings } from '../../strings';
import { pathAndLine } from './filePath';
import { useOpensFiles, type OpenFile } from './files/opensFiles';
import { useCopied } from './useCopied';

interface Props {
  path: string;
  name: string;
  className?: string;
}

/** A file an agent names, as a chip that shows it (A77), or copies its path where nothing can. */
export function FileButton(props: Props) {
  const open = useOpensFiles();
  return open ? <ShownFile {...props} open={open} /> : <CopiedPath {...props} />;
}

function ShownFile({ path, name, className, open }: Props & { open: OpenFile }) {
  return (
    <span className={cx('path', className)}>
      <Chip path={path} name={name} does={strings.files.show} onPress={() => open(pathAndLine(path))} />
    </span>
  );
}

function CopiedPath({ path, name, className }: Props) {
  const [copied, copy] = useCopied();
  return (
    <span className={cx('path', className)}>
      <Chip path={path} name={name} does={strings.bar.copyPath} onPress={() => copy(path)} />
      <span className="path-copied" aria-live="polite">
        {copied ? strings.steps.copied : ''}
      </span>
    </span>
  );
}

function Chip({ path, name, does, onPress }: Omit<Props, 'className'> & { does: string; onPress: () => void }) {
  const { triggerProps, tooltip } = useTooltip(does, 'bottom');
  return (
    <>
      <button
        type="button"
        className="path-btn"
        title={path === name ? undefined : path}
        aria-label={`${does} ${path}`}
        {...triggerProps}
        onClick={onPress}
      >
        <FileChip name={name} />
      </button>
      {tooltip}
    </>
  );
}
