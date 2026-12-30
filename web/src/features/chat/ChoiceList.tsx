import { useEffect, useRef } from 'react';
import { pressedInDialogOver } from '../../components/dialogPress';
import { moveMenuFocus } from '../../components/menuKeys';
import { cx } from '../../lib/cx';
import type { Choice } from '../../protocol/types';

const OPTION = '[role="option"]:not(:disabled)';

/** The list a composer's word opens: what the agent offers, and what is chosen. */
export function ChoiceList({
  label,
  options,
  chosen,
  takesFocus = false,
  onChoose,
}: {
  label: string;
  options: Choice[];
  chosen: string | null;
  /** The keys go on in it, with what is chosen. */
  takesFocus?: boolean;
  onChoose: (id: string) => void;
}) {
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    if (!takesFocus) return;
    const choices = list.current?.querySelectorAll<HTMLElement>('[role="option"]') ?? [];
    ([...choices].find((choice) => choice.ariaSelected === 'true') ?? choices[0])?.focus();
  }, [takesFocus]);

  // Its arrow keys, Home and End are read before the page has them, wherever the focus is: a press on the
  // word that opened it leaves that in the field, on the word or nowhere, by the browser.
  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if (e.shiftKey || e.altKey || e.ctrlKey || e.metaKey || pressedInDialogOver(list.current, e)) return;
      if (moveMenuFocus(e, list.current, OPTION)) e.stopPropagation();
    };
    document.addEventListener('keydown', onKey, true);
    return () => document.removeEventListener('keydown', onKey, true);
  }, []);

  return (
    <ul className="menu" role="listbox" aria-label={label} ref={list}>
      {options.map((option) => (
        <li key={option.id} role="none">
          <button
            type="button"
            role="option"
            aria-selected={option.id === chosen}
            className={cx('menu-item', option.id === chosen && 'selected')}
            onClick={() => onChoose(option.id)}
          >
            <span className="menu-label">{option.label}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
