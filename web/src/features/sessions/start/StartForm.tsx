import { useRef, useState, type KeyboardEvent, type RefObject } from 'react';
import type { Device } from '../../../protocol/types';
import { useConnection } from '../../../stores/connection';
import { useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import { DirectoryPicker } from '../DirectoryPicker';
import { AgentPills } from './AgentPills';
import { FolderState } from './FolderState';
import { RecentFolders } from './RecentFolders';
import { StartBox, type StartBoxHandle } from './StartBox';
import { StartSentence } from './StartSentence';
import { createParams, startAgent } from './startAgent';
import { canCarry, startSession } from './startSession';
import { useStartFolder } from './useStartFolder';

interface Props {
  device: Device;
  online: Device[];
  fieldRef: RefObject<HTMLTextAreaElement | null>;
}

/** Everything a new session starts with, from the top: where, who, what about, and the folder's state. */
export function StartForm({ device, online, fieldRef }: Props) {
  const choices = useStart((s) => s.choices);
  const busy = useStart((s) => s.run !== null);
  const connection = useConnection((s) => s.status);
  const reachable = device.online && connection === 'open';
  const folder = useStartFolder(device.device_id, reachable);
  const agent = startAgent(device, choices);
  const [browsing, setBrowsing] = useState(false);

  const canIsolate = agent?.agent.capabilities.includes('worktree') ?? false;
  const ready = reachable && agent?.agent.available === true && folder.path !== null;

  const start = (): void => {
    if (busy || !ready || agent === null || folder.path === null || !canCarry()) return;
    // A folder not looked at yet may be a repository, and the computer refuses
    // a worktree anywhere else. Starting without the one asked for would be worse.
    const isolate = choices.worktree && canIsolate && folder.probe.git?.is_repo !== false;
    void startSession(createParams(device.device_id, agent, folder.path, isolate));
  };

  // Command or Control with Enter starts from any control on the page, by way of
  // the box, which knows whether words are still on their way into it.
  const box = useRef<StartBoxHandle>(null);
  const onKeyDown = (e: KeyboardEvent<HTMLElement>): void => {
    if (e.key !== 'Enter' || !(e.metaKey || e.ctrlKey) || e.defaultPrevented) return;
    if (e.repeat || e.nativeEvent.isComposing) return;
    // An open panel is drawn elsewhere, though its keys are heard here: they are its own.
    if (!e.currentTarget.contains(e.target as Node)) return;
    e.preventDefault();
    box.current?.submit();
  };

  return (
    <>
      <div onKeyDown={onKeyDown}>
        <StartSentence
          device={device}
          online={online}
          folder={folder}
          disabled={busy}
          onBrowse={() => setBrowsing(true)}
        />
        <div className="start-parts">
          <AgentPills agents={device.agents} chosen={agent?.agent.agent ?? null} disabled={busy} />
          <StartBox
            ref={box}
            fieldRef={fieldRef}
            agent={agent}
            busy={busy}
            ready={ready}
            notice={outOfReach(device, connection === 'reconnecting')}
            onStart={start}
          />
          <div className="start-under">
            <RecentFolders recent={folder.recent} disabled={busy} />
            <FolderState
              probe={folder.probe}
              canIsolate={canIsolate}
              isolated={choices.worktree}
              disabled={busy}
            />
          </div>
        </div>
      </div>
      <DirectoryPicker
        open={browsing}
        deviceId={device.device_id}
        // One that is not there lists nothing to go on from, so that starts at home.
        {...(folder.path === null || folder.probe.status === 'missing' ? {} : { startPath: folder.path })}
        onClose={() => setBrowsing(false)}
        onPick={(path) => useStart.getState().pickFolder(path)}
      />
    </>
  );
}

/** Why the computer cannot be asked now: the page has lost the gateway, or the gateway the computer. */
function outOfReach(device: Device, reconnecting: boolean): string | null {
  if (reconnecting) return strings.connection.offline;
  return device.online ? null : strings.steps.offline(device.name);
}
