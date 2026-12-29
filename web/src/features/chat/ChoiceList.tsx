import { cx } from '../../lib/cx';
import type { Choice } from '../../protocol/types';

/** The list a composer's word opens: what the agent offers, and what is chosen. */
export function ChoiceList({
  label,
  options,
  chosen,
  onChoose,
}: {
  label: string;
  options: Choice[];
  chosen: string | null;
  onChoose: (id: string) => void;
}) {
  return (
    <ul className="menu" role="listbox" aria-label={label}>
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
