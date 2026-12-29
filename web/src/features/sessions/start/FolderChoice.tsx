import { useEffect, useRef, useState, type RefObject } from 'react';
import { FolderSearch } from 'lucide-react';
import { cx } from '../../../lib/cx';
import { relativeAgo, tildePath } from '../../../lib/format';
import { useStart } from '../../../stores/start';
import { strings } from '../../../strings';
import type { DirStatus } from '../useDirectoryProbe';
import { useEndInView } from '../useEndInView';
import { StartWord } from './StartWord';
import type { RecentFolder, StartFolder } from './useStartFolder';

/** How many of the computer's own folders the panel lists. */
const LISTED = 8;

/**
 * The folder in the sentence, and its panel: the path itself, to read whole or
 * to type, the folders used lately, and the way to any other.
 */
export function FolderChoice({
  folder,
  pathRef,
  disabled,
  onBrowse,
}: {
  folder: StartFolder;
  /** Where the sentence writes the path, as long as it has room for (`usePathFit`). */
  pathRef: RefObject<HTMLSpanElement | null>;
  disabled: boolean;
  onBrowse: () => void;
}) {
  const { path, recent, probe } = folder;
  return (
    <StartWord
      name={strings.newSession.workingDirectory}
      valueText={path === null ? '…' : tildePath(path)}
      word={<span className="start-word-text" ref={pathRef} title={path ?? undefined} />}
      popup="menu"
      disabled={disabled || path === null}
    >
      {(done) => (
        <div className="start-folders">
          <PathField path={path ?? ''} status={probe.status} onDone={done} />
          <FolderList
            chosen={path}
            recent={recent.slice(0, LISTED)}
            onPick={(next) => {
              useStart.getState().pickFolder(next);
              done();
            }}
          />
          <button
            type="button"
            className="menu-item start-browse"
            onClick={() => {
              done();
              onBrowse();
            }}
          >
            <FolderSearch size={15} aria-hidden />
            <span className="menu-label">{strings.start.chooseFolder}</span>
          </button>
        </div>
      )}
    </StartWord>
  );
}

const statusWord = (status: DirStatus): string =>
  ({
    idle: '',
    checking: strings.newSession.dirChecking,
    exists: strings.newSession.dirExists,
    missing: strings.newSession.dirMissing,
  })[status];

/**
 * The path, whole. What is typed counts at once, so there is nothing to
 * confirm: Enter closes the panel. The words are kept here because an emptied
 * field stands empty while the page falls back on the computer's usual folder.
 */
function PathField({
  path,
  status,
  onDone,
}: {
  path: string;
  status: DirStatus;
  onDone: () => void;
}) {
  const [typed, setTyped] = useState(path);
  const field = useRef<HTMLInputElement>(null);
  useEndInView(field, typed);
  // Typing is one key away with a keyboard at hand. On a phone the field would
  // bring up the keys over the folders the panel was opened for.
  useEffect(() => {
    if (window.matchMedia?.('(pointer: coarse)').matches) return;
    field.current?.focus({ preventScroll: true });
  }, []);

  return (
    <label className="field start-path-field">
      <input
        ref={field}
        className="mono"
        value={typed}
        spellCheck={false}
        autoCapitalize="off"
        autoCorrect="off"
        aria-label={strings.newSession.workingDirectory}
        onChange={(e) => {
          setTyped(e.target.value);
          useStart.getState().typeFolder(e.target.value);
        }}
        onKeyDown={(e) => {
          if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
          e.preventDefault();
          onDone();
        }}
      />
      <span className={cx('start-path-status', status)}>{statusWord(status)}</span>
    </label>
  );
}

function FolderList({
  chosen,
  recent,
  onPick,
}: {
  chosen: string | null;
  recent: RecentFolder[];
  onPick: (path: string) => void;
}) {
  if (recent.length === 0) return null;
  return (
    <ul className="menu" role="listbox" aria-label={strings.start.recent}>
      {recent.map((entry) => (
        <li key={entry.path} role="none">
          <button
            type="button"
            role="option"
            aria-selected={entry.path === chosen}
            className={cx('menu-item start-folder', entry.path === chosen && 'selected')}
            onClick={() => onPick(entry.path)}
          >
            <span className="menu-label">{tildePath(entry.path)}</span>
            <span className="menu-desc">{relativeAgo(entry.last_used)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
