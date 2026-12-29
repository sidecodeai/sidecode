import { useRef } from 'react';
import { phrase } from '../../../components/phrase';
import { tildePath } from '../../../lib/format';
import type { Device } from '../../../protocol/types';
import { strings } from '../../../strings';
import { DeviceChoice } from './DeviceChoice';
import { FolderChoice } from './FolderChoice';
import { usePathFit } from './usePathFit';
import type { StartFolder } from './useStartFolder';

interface Props {
  device: Device;
  online: Device[];
  folder: StartFolder;
  disabled: boolean;
  onBrowse: () => void;
}

/**
 * "Starting on mac-studio-office in ~/dev/web": where the session will run, each
 * name to be changed where it stands. The sentence is in two halves with a name
 * in each, so that where it takes two lines it breaks between them.
 */
export function StartSentence({ device, online, folder, disabled, onBrowse }: Props) {
  const line = useRef<HTMLDivElement>(null);
  const path = useRef<HTMLSpanElement>(null);
  usePathFit(line, path, folder.path === null ? '…' : tildePath(folder.path));

  const words = strings.start.lead;
  const half = words.indexOf('{b}');
  return (
    <div className="start-lead start-sentence" ref={line}>
      <div className="start-half">
        {phrase(words.slice(0, half), {
          a: <DeviceChoice device={device} online={online} disabled={disabled} />,
        })}
      </div>
      <div className="start-half">
        {phrase(words.slice(half), {
          b: <FolderChoice folder={folder} pathRef={path} disabled={disabled} onBrowse={onBrowse} />,
        })}
      </div>
    </div>
  );
}
