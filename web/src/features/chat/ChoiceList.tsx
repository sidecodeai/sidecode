import { useEffect, useRef } from 'react';
import { cx } from '../../lib/cx';
import type { Choice } from '../../protocol/types';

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
