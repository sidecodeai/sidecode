import { useMemo } from 'react';
import { Modal } from '../../components/Modal';
import { useChat } from '../../stores/chat';
import { draftOf, useDrafts } from '../../stores/drafts';
import { inputsOf, waitingDraft, type PastInput } from '../../stores/inputHistory';
import { strings } from '../../strings';
import { EarlierEnd } from './EarlierEnd';
import './earlierMessages.css';

interface Props {
  sessionKey: string;
  onTake: (input: PastInput) => void;
  onTakeDraft: () => void;
  onClose: () => void;
}

/** More than three lines of a dialog can hold: a pasted log is not laid out for the sake of its head. */
const IN_SIGHT = 600;

/**
 * The inputs of a conversation for a screen without Up and Down (`docs/DESIGN.md` § "The composer"), the
 * newest first. A press writes one into the field and sends nothing.
 */
export function EarlierMessages({ sessionKey, onTake, onTakeDraft, onClose }: Props) {
  const timeline = useChat((s) => s.sessions[sessionKey]?.timeline);
  const queue = useChat((s) => s.sessions[sessionKey]?.queue);
  const hasOlder = useChat((s) => s.sessions[sessionKey]?.historyHasMore === true);
  const draft = useDrafts((s) => waitingDraft(draftOf(sessionKey)(s)));
  const inputs = useMemo(
    () => (timeline && queue ? inputsOf({ timeline, queue }).reverse() : []),
    [timeline, queue],
  );

  return (
    <Modal open onClose={onClose} title={strings.compose.earlier} width={560} showClose>
      <ul className="past-inputs">
        {draft === null ? null : <Row name={strings.compose.yourDraft} words={draft} onPress={onTakeDraft} />}
        {inputs.map((input) => (
          <Row key={input.id} words={input.text} onPress={() => onTake(input)} />
        ))}
      </ul>
      {hasOlder ? <EarlierEnd sessionKey={sessionKey} /> : null}
      {hasOlder || inputs.length > 0 ? null : <p className="hint">{strings.compose.earlierNone}</p>}
    </Modal>
  );
}

function Row({ name, words, onPress }: { name?: string; words: string; onPress: () => void }) {
  return (
    <li>
      <button type="button" className="past-input" onClick={onPress}>
        {name ? <span className="past-input-name">{name}</span> : null}
        <span className="past-input-words">{words.trim().slice(0, IN_SIGHT)}</span>
      </button>
    </li>
  );
}
