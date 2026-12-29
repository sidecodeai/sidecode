import type { ReactNode } from 'react';
import { phrase } from '../../../components/HintRow';
import { tildePath } from '../../../lib/format';
import { strings } from '../../../strings';
import type { AskNote } from './unsaid';
import { VisiblePath } from './VisibleText';

/** What makes a command or a change more than it looks, in words. */
export function AskNotes({ notes }: { notes: readonly AskNote[] }) {
  if (notes.length === 0) return null;
  return (
    <p className="ask-note">
      <span className="facts">
        {notes.map((note) => (
          <span key={note.says}>
            {/* A command in the background does no more than the same one in front does. */}
            {note.says === 'inBackground' ? words(note) : <span className="ask-warning">{words(note)}</span>}
          </span>
        ))}
      </span>
    </p>
  );
}

function words(note: AskNote): ReactNode {
  const said = strings.approvals.notes[note.says];
  if (note.says !== 'alsoWrites') return said;
  return phrase(said, { a: <VisiblePath path={tildePath(note.folder)} /> });
}
