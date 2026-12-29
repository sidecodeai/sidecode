import { useEffect, useRef, type ReactNode } from 'react';
import { Popover } from '../../components/Popover';
import { cx } from '../../lib/cx';
import { useNarrow } from '../chat/useNarrow';

/** One thing to narrow the list to. */
export interface Choice {
  id: string;
  /** What the filter says once it is chosen. */
  word: string;
  /** What its row in the filter's list draws, where that is more than the word. */
  label?: ReactNode;
}

interface Props {
  /** What it narrows the list by, for assistive technology. */
  name: string;
  /** What it says while it narrows nothing, and the first row of its list. */
  none: string;
  choices: Choice[];
  chosen: string | null;
  onChoose: (id: string | null) => void;
}

/** A filter of the Sessions page: the word it is set to, which opens the list of the others. */
export function FilterWord({ name, none, choices, chosen, onChoose }: Props) {
  const narrow = useNarrow();
  const text = useRef<HTMLSpanElement>(null);
  // What was chosen can be gone from the list, as a device that was removed is.
  const word = chosen === null ? none : (choices.find(({ id }) => id === chosen)?.word ?? chosen);
  return (
    <Popover
      className="sessions-filter"
      triggerClassName={cx('sessions-word', chosen !== null && 'chosen')}
      ariaLabel={name}
      valueText={word}
      label={
        <span className="sessions-word-text" ref={text}>
          {word}
        </span>
      }
      popup="listbox"
      // The words end the row, or on a phone begin one.
      align={narrow ? 'start' : 'end'}
      chevron={false}
    >
      {(close) => (
        <Choices
          name={name}
          rows={[{ id: null, word: none }, ...choices]}
          chosen={chosen}
          onChoose={(id) => {
            onChoose(id);
            close();
            text.current?.closest('button')?.focus();
          }}
        />
      )}
    </Popover>
  );
}

interface ChoicesProps {
  name: string;
  rows: (Omit<Choice, 'id'> & { id: string | null })[];
  chosen: string | null;
  onChoose: (id: string | null) => void;
}

function Choices({ name, rows, chosen, onChoose }: ChoicesProps) {
  const list = useRef<HTMLUListElement>(null);
  // The panel stands at the end of the page, where Tab would not find it.
  useEffect(() => {
    const row = list.current?.querySelector<HTMLElement>('[aria-selected="true"], [role="option"]');
    row?.focus({ preventScroll: true });
  }, []);

  return (
    <ul className="menu" role="listbox" aria-label={name} ref={list}>
      {rows.map(({ id, word, label }) => (
        <li key={id ?? ''} role="none">
          <button
            type="button"
            role="option"
            aria-selected={id === chosen}
            className={cx('menu-item', id === chosen && 'selected')}
            onClick={() => onChoose(id)}
          >
            <span className="menu-label">{label ?? word}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
