import { cx } from '../../../lib/cx';
import { CopyButton } from './CopyButton';

interface Props {
  /** All the bubble says, as it was written: a reply with its Markdown. */
  text: string;
  label: string;
  /** Which upper corner of the bubble it stands on: the one towards the middle of the column. */
  corner: 'left' | 'right';
}

/**
 * The button on a bubble's corner that copies all of it, where dragging would
 * take one paragraph after another. It waits for the pointer or the keyboard,
 * and in a bubble taller than the page it stays in sight
 * (`docs/DESIGN.md` § "The timeline"). The bubble is its containing block.
 */
export function CopyWhole({ text, label, corner }: Props) {
  return (
    <span className={cx('copy-whole', corner)}>
      <CopyButton text={text} label={label} />
    </span>
  );
}
