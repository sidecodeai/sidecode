import { Check } from 'lucide-react';
import './itemGlyph.css';

export type ItemStatus = 'todo' | 'doing' | 'done';

interface Props {
  status: ItemStatus;
  /** What a screen reader hears, where no heading over the item has said it. */
  label?: string;
}

/** Where an item of a list stands: a hollow circle for to do, a filled dot for doing, a check for done. */
export function ItemGlyph({ status, label }: Props) {
  return (
    <span
      className="item-glyph"
      data-status={status}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      {status === 'done' ? <Check size={13} /> : null}
    </span>
  );
}
