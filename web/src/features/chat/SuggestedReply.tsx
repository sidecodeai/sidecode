/**
 * A83 — a suggested reply over the empty field, where its placeholder would be: the words, and behind
 * them the key that takes them, or on a touch screen the button that does. The words belong to nobody
 * yet, so a press on them goes through to the field, and a screen reader hears them as the field's hint
 * (`hintId`) rather than as what it holds.
 */
import { ArrowDownLeft } from 'lucide-react';
import { useMedia } from '../../lib/useMedia';
import { strings } from '../../strings';
import './suggestedReply.css';

interface Props {
  text: string;
  hintId: string;
  onTake: () => void;
}

export function SuggestedReply({ text, hintId, onTake }: Props) {
  const isTouched = useMedia('(pointer: coarse)');
  return (
    <div className="suggestion">
      <span className="suggestion-words" aria-hidden="true">
        {text}
      </span>
      {isTouched ? (
        <button
          type="button"
          className="suggestion-take"
          aria-label={strings.compose.useSuggestion}
          onClick={onTake}
        >
          <ArrowDownLeft aria-hidden />
        </button>
      ) : (
        <kbd className="suggestion-key" aria-hidden="true">
          Tab
        </kbd>
      )}
      <span id={hintId} hidden>
        {strings.compose.suggested(text)}
      </span>
    </div>
  );
}
