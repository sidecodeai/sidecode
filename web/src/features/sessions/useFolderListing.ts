import { useCallback, useEffect, useState } from 'react';
import { errorText } from '../../lib/errors';
import { baseName, tildePath } from '../../lib/format';
import { rpc } from '../../lib/gateway';
import { RequestError } from '../../lib/ws';
import type { DirsResult } from '../../protocol/frames';
import { isOnline, useConnection } from '../../stores/connection';
import { strings } from '../../strings';

/** The home folder by the name every shell has for it, until the computer says where it is. */
const HOME = '~';

/** One press that asks for a folder: a new one each time, for the same folder can be asked for again. */
interface Asked {
  path: string;
}

/** A folder that was asked for and could not be read. */
interface Refusal extends Asked {
  error: unknown;
}

export interface FolderListing {
  /** The folder on screen; null until one has been read. */
  listing: DirsResult | null;
  /** The path of the folder on screen or, with none there yet, of the one asked for. */
  place: string;
  /** Whether the computer is still to answer for the folder asked for last. */
  reading: boolean;
  /** Why that folder could not be read, in the reader's words. */
  reason: string | null;
  /** Whether it is that folder alone which the computer refuses, so that its home may still be read. */
  canGoHome: boolean;
  /** Asks for a folder, and without a path for the computer's home. */
  open: (path?: string) => void;
  /** Asks once more for the folder asked for last. */
  askAgain: () => void;
  /** Puts a folder on screen that has been read already, whatever else was asked for. */
  standIn: (folder: DirsResult) => void;
}

/** The computer's answer where it is about the folder itself. Any other failure lies on the way to that. */
const answerOf = (error: unknown): 'forbidden' | 'not_found' | null =>
  error instanceof RequestError && (error.code === 'forbidden' || error.code === 'not_found') ? error.code : null;

/** Why a folder is not on screen. One that is refused goes by its name: the path on screen can be another's. */
function reasonOf({ path, error }: Refusal): string {
  const name = baseName(tildePath(path));
  switch (answerOf(error)) {
    case 'forbidden':
      return strings.newSession.browseForbidden(name);
    case 'not_found':
      return strings.newSession.browseMissing(name);
    default:
      return errorText(error);
  }
}

/**
 * Reads the folders of a computer, one at a time and `startPath` first. The one
 * on screen stays until another is read, and so does the reason that another
 * could not be. A folder asked for without a connection, or whose answer was
 * lost with one, stays asked for, since a read changes nothing: it is sent as
 * soon as there is a connection, and that there is none is the reason until then.
 */
export function useFolderListing(deviceId: string, startPath: string = HOME): FolderListing {
  const connected = useConnection((s) => isOnline(s.status));
  const [listing, setListing] = useState<DirsResult | null>(null);
  const [asked, setAsked] = useState<Asked | null>({ path: startPath });
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [start, setStart] = useState(startPath);

  const open = (path: string = HOME): void => {
    setAsked({ path });
    // With no folder on screen for the reason to stand over, a second try looks like the first.
    if (listing === null) setRefusal(null);
  };

  const standIn = useCallback((folder: DirsResult) => {
    setListing(folder);
    setAsked(null);
    setRefusal(null);
  }, []);

  // The page can learn that the folder to begin with is not there, and then has another.
  if (start !== startPath) {
    setStart(startPath);
    if (listing === null) open(startPath);
  }

  const cutOff = asked !== null && !connected;
  // What was said of the folder before this one does not come back with the connection.
  if (cutOff && refusal !== null) setRefusal(null);

  useEffect(() => {
    if (asked === null || !connected) return;
    let overtaken = false;
    // Asked for no folder in particular, the computer answers with its home.
    const named = asked.path === HOME ? {} : { path: asked.path };
    rpc('device.dirs', { device_id: deviceId, ...named }).then(
      (folder) => {
        if (!overtaken) standIn(folder);
      },
      (error: unknown) => {
        // Nobody refused what the connection was lost under.
        if (overtaken || !isOnline(useConnection.getState().status)) return;
        setAsked(null);
        setRefusal({ path: asked.path, error });
      },
    );
    return () => {
      overtaken = true;
    };
  }, [asked, connected, deviceId, standIn]);

  const last = asked ?? refusal;

  return {
    listing,
    place: (listing ?? last)?.path ?? HOME,
    reading: asked !== null && connected,
    reason: cutOff ? strings.errors.disconnected : refusal && reasonOf(refusal),
    canGoHome: refusal !== null && answerOf(refusal.error) !== null && tildePath(refusal.path) !== HOME,
    open,
    askAgain: () => open(last?.path),
    standIn,
  };
}
