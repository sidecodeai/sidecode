import type { ReactNode } from 'react';
import { FileChip } from '../../components/FileChip';
import { fileBadge } from '../../lib/fileBadge';
import { stepObject } from '../../lib/steps';
import { strings } from '../../strings';
import { CodeCard } from './blocks/CodeCard';
import { CopyButton } from './blocks/CopyButton';
import { PatchCard } from './blocks/DiffView';
import { countOf, drawnLines, inShort, patchLines } from './blocks/patchLines';
import { codeLabel, type CodeLabel } from './codeLanguage';

interface Props {
  /** What stands after the three marks: the language, and the rest of that line. */
  info: string;
  meta?: string;
  source: string;
  /** The highlighted code. */
  children: ReactNode;
}

/** A fenced block of code in a reply: what it is, the way to copy it, and the code. */
export function CodeFence({ info, meta, source, children }: Props) {
  const label = codeLabel(info, meta);
  const copy = <CopyButton text={source} label={strings.chat.copyCode} />;
  if (label.language?.name === 'Diff') return <DiffFence label={label} source={source} copy={copy} />;
  const head = headOf(label);
  return (
    <CodeCard
      className={head === null ? 'bare' : undefined}
      head={head}
      aside={copy}
      lines={source.replace(/\n$/, '').split('\n').length}
    >
      {children}
    </CodeCard>
  );
}

function DiffFence({ label, source, copy }: { label: CodeLabel; source: string; copy: ReactNode }) {
  const lines = patchLines(source);
  const file = label.file ?? lines.find(({ kind }) => kind === 'file')?.text;
  return (
    <PatchCard
      head={headOf({ ...label, file })}
      aside={
        <>
          {copy}
          {inShort(countOf(lines))}
        </>
      }
      lines={drawnLines(source)}
    />
  );
}

function headOf({ file, language }: CodeLabel): ReactNode {
  if (file !== undefined) return <FileChip name={stepObject('read', file)} tone="quiet" />;
  if (language === undefined) return null;
  const badge = fileBadge(`a.${language.extension}`);
  return (
    <span className="file-chip" data-tone="quiet">
      <span className="file-badge" data-long={badge.length > 2 || undefined} aria-hidden>
        {badge}
      </span>
      <span className="file-name">{language.name}</span>
    </span>
  );
}
