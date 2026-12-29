import { useRef, type ReactNode } from 'react';
import { Popover } from '../../../components/Popover';

interface Props {
  /** What the word is, for assistive technology, and what it says. */
  name: string;
  valueText: string;
  word: ReactNode;
  popup: 'menu' | 'listbox';
  disabled: boolean;
  /** The panel's content; `done` closes the panel, with focus back on the word. */
  children: (done: () => void) => ReactNode;
}

/** A word of the page's sentence that can be changed: it opens a panel under itself. */
export function StartWord({ name, valueText, word, popup, disabled, children }: Props) {
  const root = useRef<HTMLDivElement>(null);
  return (
    <div className="start-word-root" ref={root}>
      <Popover
        chevron={false}
        popup={popup}
        disabled={disabled}
        ariaLabel={name}
        valueText={valueText}
        triggerClassName="start-word"
        label={word}
      >
        {(close) =>
          children(() => {
            close();
            root.current?.querySelector('button')?.focus();
          })
        }
      </Popover>
    </div>
  );
}
