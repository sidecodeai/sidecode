import type { ReactNode } from 'react';
import { BreakablePath } from '../../../components/BreakablePath';
import { FileChip } from '../../../components/FileChip';
import { phrase } from '../../../components/HintRow';
import { andMore } from '../../../lib/filesNamed';
import { tildePath } from '../../../lib/format';
import { stepObject } from '../../../lib/steps';
import { strings } from '../../../strings';
import type { DiffInfo } from '../../../protocol/types';
import { textRuns } from '../cards/textRuns';
import { useShownWhole } from '../openedSteps';
import { changedFiles, type ChangedFile } from './changedFiles';
import { CodeCard } from './CodeCard';
import { inShort, type PatchLine } from './patchLines';

/** As a patch has them, so that lines copied out of the card are a patch again. */
const SIGNS: Partial<Record<PatchLine['kind'], string>> = { add: '+', del: '-', same: ' ' };

/** More files than this are held at the first of them, the way a long run of steps is (`foldRows.ts`). */
const LONG = 6;
const KEPT = 5;

interface Props {
  diff: DiffInfo;
  /** How many files it changes besides the one `diff` names. */
  others: number;
  /** Remembers under this name what of it is shown to its end (`openedSteps.ts`). */
  name?: string;
}

/**
 * A change, as a card for every file of it: which one, how much, and the lines
 * themselves. That a patch was cut is for whoever draws the change to say.
 */
export function DiffView({ diff, others, name }: Props) {
  return <ChangedFileCards files={changedFiles(diff, others)} name={name} />;
}

interface CardsProps {
  files: readonly ChangedFile[];
  name?: string;
  /** Draws a line and the break that ends it, "\r\n" in some files, where that is more than its letters. */
  draw?: (line: string) => ReactNode;
}

/** The cards of the files of a change. Where they are many, words under the first of them bring the others. */
export function ChangedFileCards({ files, name, draw }: CardsProps) {
  const [whole, toggle] = useShownWhole(name && `${name}:files`);
  const long = files.length > LONG;
  return (
    <>
      {files.slice(0, long && !whole ? KEPT : files.length).map((file, index) => (
        <PatchCard
          key={index}
          head={<FileHead file={file} />}
          aside={file.count ? inShort(file.count) : null}
          lines={file.lines}
          name={name && `${name}:${file.path}`}
          draw={draw}
          group
        />
      ))}
      {long ? (
        <button type="button" className="code-card-more" aria-expanded={whole} onClick={toggle}>
          {whole ? strings.common.showLess : strings.steps.moreFiles(files.length - KEPT)}
        </button>
      ) : null}
    </>
  );
}

/**
 * The file a card is about: its name, where it is and what becomes of it. With
 * others that nobody names, how many they are, and its own path in full.
 */
function FileHead({ file: { path, folder, fate, movedTo, others } }: { file: ChangedFile }) {
  const isWhole = others > 0;
  const name = shown(isWhole ? tildePath(path) : stepObject('edit', path));
  const chip = (
    <FileChip name={name} tone="quiet">
      {isWhole ? <BreakablePath path={name} /> : name}
    </FileChip>
  );
  return (
    <span className="code-card-file" dir="ltr">
      {phrase(andMore('{a}', others), { a: chip })}
      {folder || fate ? <Place folder={folder} fate={fate} /> : null}
      {movedTo === undefined ? null : (
        <span className="code-card-fate">
          {phrase(strings.steps.movedTo, { a: <BreakablePath path={shown(movedTo)} /> })}
        </span>
      )}
    </span>
  );
}

/** The folder, and behind the last line of it whether the file is new or goes. */
function Place({ folder, fate }: Pick<ChangedFile, 'folder' | 'fate'>) {
  return (
    <span className="code-card-place">
      {folder ? (
        <span className="code-card-folder">
          <BreakablePath path={shown(folder)} />
        </span>
      ) : null}{' '}
      {fate ? <span className="code-card-fate">{strings.steps.fate[fate]}</span> : null}
    </span>
  );
}

/**
 * A name with nothing hidden in it. This is the only place where a request
 * names the files after its first, and somebody decides by it.
 */
const shown = (text: string): string =>
  textRuns(text)
    .map((run) => run.text)
    .join('');

interface PatchCardProps {
  head: ReactNode;
  aside: ReactNode;
  lines: readonly PatchLine[];
  name?: string;
  draw?: (line: string) => ReactNode;
  group?: boolean;
}

/** The lines of a change, each with its sign. */
export function PatchCard({ lines, draw = asWritten, ...card }: PatchCardProps) {
  return (
    <CodeCard className="diff" lines={lines.length} {...card}>
      {(count) =>
        lines.slice(0, count).map(({ kind, text }, index) => (
          <span key={index} className={`diff-line ${kind}`}>
            <i className="diff-sign">{SIGNS[kind]}</i>
            {draw(`${kind === 'gap' ? '⋯ ' : ''}${text}\n`)}
          </span>
        ))
      }
    </CodeCard>
  );
}

const asWritten = (line: string): string => line;
