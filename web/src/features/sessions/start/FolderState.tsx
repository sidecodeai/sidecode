import { FolderX, GitBranch } from 'lucide-react';
import { Extra, HintRow } from '../../../components/HintRow';
import { Switch } from '../../../components/Switch';
import { useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import type { DirectoryProbe } from '../useDirectoryProbe';

/**
 * What the computer says of the folder: its branch, or that it is no
 * repository, or that it is not there. In a repository the session can have a
 * worktree of its own, with an agent that takes one.
 */
export function FolderState({
  probe,
  canIsolate,
  isolated,
  disabled,
}: {
  probe: DirectoryProbe;
  canIsolate: boolean;
  isolated: boolean;
  disabled: boolean;
}) {
  return (
    <div className="start-state">
      <div role="status">
        <StateWords probe={probe} />
      </div>
      {canIsolate && probe.git?.is_repo ? (
        <div className="start-worktree">
          <span aria-hidden>{strings.start.worktree}</span>
          <Switch
            checked={isolated}
            onChange={(on) => useStart.getState().setWorktree(on)}
            label={strings.start.worktree}
            disabled={disabled}
          />
        </div>
      ) : null}
    </div>
  );
}

function StateWords({ probe: { status, git } }: { probe: DirectoryProbe }) {
  if (status === 'missing') {
    return (
      <HintRow icon={<FolderX />} className="start-missing">
        {strings.start.missing}
      </HintRow>
    );
  }
  if (git === null) return null;
  if (!git.is_repo) return <HintRow icon={<GitBranch />}>{strings.start.noRepo}</HintRow>;
  if (!git.branch) return git.dirty ? <HintRow icon={<GitBranch />}>{strings.start.uncommitted}</HintRow> : null;
  return (
    <HintRow icon={<GitBranch />}>
      {strings.start.branch(git.branch)}
      {git.dirty ? <Extra>{strings.start.uncommitted}</Extra> : null}
    </HintRow>
  );
}
