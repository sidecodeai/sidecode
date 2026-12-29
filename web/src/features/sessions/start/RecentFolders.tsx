import { Folder } from 'lucide-react';
import { Extra, HintRow, Obj } from '../../../components/HintRow';
import { relativeAgo, splitFolder, tildePath } from '../../../lib/format';
import { useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import type { RecentFolder } from './useStartFolder';

/** How many stand under the box; the folder's own panel lists more. */
const SHOWN = 3;

/** The folders used on the computer lately, one press away. */
export function RecentFolders({ recent, disabled }: { recent: RecentFolder[]; disabled: boolean }) {
  if (recent.length === 0) return null;
  return (
    <fieldset className="start-recent" disabled={disabled}>
      <legend className="sr-only">{strings.start.recent}</legend>
      {recent.slice(0, SHOWN).map((folder) => (
        <FolderRow key={folder.path} folder={folder} />
      ))}
    </fieldset>
  );
}

function FolderRow({ folder: { path, last_used } }: { folder: RecentFolder }) {
  const [head, name] = splitFolder(tildePath(path));
  return (
    <HintRow icon={<Folder />} title={path} onClick={() => useStart.getState().pickFolder(path)}>
      <Obj>{name}</Obj>
      {head === '' ? null : <span className="start-parent">{` · ${head.replace(/(.)\/$/, '$1')}`}</span>}
      <Extra>{relativeAgo(last_used)}</Extra>
    </HintRow>
  );
}
