import { useEffect, useState } from 'react';
import { rpc } from '../../../lib/gateway';
import type { DirsResult } from '../../../protocol/frames';
import { useStart } from '../../../stores/start';
import { useDirectoryProbe, type DirectoryProbe } from '../useDirectoryProbe';

export type RecentFolder = DirsResult['recent'][number];

export interface StartFolder {
  /** Where the session starts; null until the computer has said where it was last used. */
  path: string | null;
  /** The folders used on the computer lately, the newest first. */
  recent: RecentFolder[];
  probe: DirectoryProbe;
}

/** What a computer says when it is asked for no folder in particular. */
interface Listing {
  deviceId: string;
  /** Where the page starts there: the folder last used, or else its home. */
  usual: string;
  recent: RecentFolder[];
}

const NO_FOLDERS: RecentFolder[] = [];

/** Its home by the name every shell knows, for a computer that could not say. */
const HOME = '~';

/**
 * The folder a new session starts in: the one chosen, else the one last used on
 * the computer, else its home. `reachable` is false while a request to the
 * computer could only fail, and nothing is asked then.
 */
export function useStartFolder(deviceId: string, reachable: boolean): StartFolder {
  const chosen = useStart((s) => s.choices.folder)?.trim();
  const listing = useListing(deviceId, reachable);
  const path = chosen ? chosen : (listing?.usual ?? null);
  return {
    path,
    recent: listing?.recent ?? NO_FOLDERS,
    probe: useDirectoryProbe(reachable ? deviceId : null, path ?? ''),
  };
}

/**
 * Asked for again when the computer is back. That brings newer folders but
 * leaves the one the page has named: it changes only when the person changes it.
 */
function useListing(deviceId: string, reachable: boolean): Listing | null {
  const [listing, setListing] = useState<Listing | null>(null);

  useEffect(() => {
    if (!reachable) return;
    let stale = false;
    const keep = (usual: string, recent: RecentFolder[] | null): void => {
      if (stale) return;
      setListing((held) => {
        const known = held?.deviceId === deviceId ? held : null;
        return {
          deviceId,
          usual: known?.usual ?? usual,
          recent: recent ?? known?.recent ?? NO_FOLDERS,
        };
      });
    };
    rpc('device.dirs', { device_id: deviceId }).then(
      ({ path, recent }) => keep(recent[0]?.path ?? path, recent),
      () => keep(HOME, null),
    );
    return () => {
      stale = true;
    };
  }, [deviceId, reachable]);

  return listing?.deviceId === deviceId ? listing : null;
}
