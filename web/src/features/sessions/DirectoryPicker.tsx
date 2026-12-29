import { useState } from 'react';
import { ChevronUp, Folder, FolderPlus, GitBranch } from 'lucide-react';
import { BreakablePath } from '../../components/BreakablePath';
import { Button } from '../../components/Button';
import { FormError } from '../../components/Field';
import { Modal } from '../../components/Modal';
import { NewFolderRow } from './NewFolderRow';
import { useFolderListing } from './useFolderListing';
import { errorText, saysNoConnection } from '../../lib/errors';
import { rpc } from '../../lib/gateway';
import { RequestError } from '../../lib/ws';
import { tildePath } from '../../lib/format';
import { isOnline, useConnection } from '../../stores/connection';
import { strings } from '../../strings';
import type { DirsResult } from '../../protocol/frames';

interface Props {
  open: boolean;
  deviceId: string;
  startPath?: string;
  onClose: () => void;
  onPick: (path: string) => void;
}

/**
 * Mounting the picker only while it is open keeps the first listing out of an
 * effect that would otherwise have to reset state synchronously on every open.
 */
export function DirectoryPicker(props: Props) {
  if (!props.open) return null;
  return <Picker {...props} />;
}

/**
 * A37: two refusals have a sentence of the picker's own. For `conflict` the
 * device reports an existing entry of any kind, and a person only needs to know
 * the name is taken; its `forbidden` is English in every language of the app.
 * The others are said as anywhere in the app: `not_found`, a device that is
 * offline and a timeout in the app's words, and `bad_request`, which says what
 * a name may not contain, in the device's.
 */
function mkdirErrorText(error: unknown): string {
  const code = error instanceof RequestError ? error.code : null;
  if (code === 'conflict') return strings.newSession.newFolderExists;
  if (code === 'forbidden') return strings.newSession.newFolderForbidden;
  return errorText(error);
}

function Picker({ deviceId, startPath, onClose, onPick }: Props) {
  const { listing, place, reading, reason, canGoHome, open, askAgain, standIn } = useFolderListing(
    deviceId,
    startPath,
  );
  const connected = useConnection((s) => isOnline(s.status));
  const [naming, setNaming] = useState(false);
  const [folderName, setFolderName] = useState('');
  const [folderBusy, setFolderBusy] = useState(false);
  const [folderError, setFolderError] = useState<string | null>(null);
  if (connected && folderError !== null && saysNoConnection(folderError)) setFolderError(null);

  const openDir = (path: string) => {
    // The name being typed belongs to the directory on screen, so leaving it
    // takes the row with it.
    setNaming(false);
    open(path);
  };

  const startNaming = () => {
    if (!listing) return;
    // One asked for before it must not come and take the directory from under the name.
    standIn(listing);
    setFolderName('');
    setFolderError(null);
    setNaming(true);
  };

  /**
   * A37: the reply is the new directory's own listing, so making a folder is
   * also walking into it — "Use this folder" then picks what was just made.
   */
  const createFolder = () => {
    const name = folderName.trim();
    if (!listing || name === '' || folderBusy) return;
    setFolderBusy(true);
    setFolderError(null);
    void rpc('device.mkdir', { device_id: deviceId, path: listing.path, name })
      .then((made) => {
        standIn(made);
        setNaming(false);
        setFolderName('');
      })
      .catch((err: unknown) => {
        setFolderError(mkdirErrorText(err));
      })
      .finally(() => {
        setFolderBusy(false);
      });
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={strings.newSession.browseTitle}
      width={520}
      showClose
      footer={
        <>
          <Button onClick={onClose}>{strings.common.cancel}</Button>
          <Button
            variant="primary"
            disabled={!listing}
            onClick={() => {
              if (listing) onPick(listing.path);
              onClose();
            }}
          >
            {strings.newSession.browseUse}
          </Button>
        </>
      }
    >
      <div className="picker-head">
        <div className="picker-path mono">
          {listing === null && reason === null ? (
            strings.common.loading
          ) : (
            <BreakablePath path={tildePath(place)} />
          )}
        </div>
        <Button small disabled={!listing || naming} onClick={startNaming}>
          <FolderPlus size={14} aria-hidden />
          {strings.newSession.newFolder}
        </Button>
      </div>
      {naming ? (
        <NewFolderRow
          name={folderName}
          busy={folderBusy}
          error={folderError}
          onChange={setFolderName}
          onSubmit={createFolder}
          onCancel={() => setNaming(false)}
        />
      ) : null}
      {listing === null && reason ? (
        <Unread reason={reason} onRetry={askAgain} onHome={canGoHome ? () => open() : null} />
      ) : null}
      {listing ? <FormError text={reason} /> : null}
      {listing ? <FolderList listing={listing} reading={reading} onOpen={openDir} /> : null}
    </Modal>
  );
}

interface UnreadProps {
  reason: string;
  onRetry: () => void;
  /** Null where the home folder could be read no better. */
  onHome: (() => void) | null;
}

/** Where the folders of the one to begin with would be, when that could not be read: why, and the ways on. */
function Unread({ reason, onRetry, onHome }: UnreadProps) {
  return (
    <div className="picker-unread">
      <span role="alert">{reason}</span>
      <div className="picker-unread-acts">
        <Button small onClick={onRetry}>
          {strings.common.retry}
        </Button>
        {onHome ? (
          <Button small onClick={onHome}>
            {strings.newSession.browseHome}
          </Button>
        ) : null}
      </div>
    </div>
  );
}

interface FolderListProps {
  listing: DirsResult;
  reading: boolean;
  onOpen: (path: string) => void;
}

/** The way up from the folder on screen, and the folders in it. */
function FolderList({ listing: { parent, entries }, reading, onOpen }: FolderListProps) {
  return (
    <ul className="picker-list scroll-thin">
      {parent ? (
        <li>
          <button type="button" onClick={() => onOpen(parent)}>
            <ChevronUp size={15} aria-hidden />
            <span>{strings.newSession.browseUp}</span>
          </button>
        </li>
      ) : null}
      {entries.map((entry) => (
        <li key={entry.path}>
          <button type="button" onClick={() => onOpen(entry.path)}>
            <Folder size={15} aria-hidden />
            <span className="mono">{entry.name}</span>
            {entry.is_git ? <GitBranch size={13} aria-hidden className="picker-git" /> : null}
          </button>
        </li>
      ))}
      {entries.length === 0 && !reading ? (
        <li className="picker-empty hint">{strings.newSession.browseEmpty}</li>
      ) : null}
    </ul>
  );
}
