/** The head of a page that is one card (`.page-card`): the product's mark, and what the card is for. */
import { Mark } from './Mark';

interface Props {
  title: string | null;
  /**
   * Every title the card may change to while what is under it stays where it is: there is room for
   * the tallest of them, whichever it has.
   */
  among?: readonly string[];
}

export function CardHead({ title, among = [] }: Props) {
  return (
    <div className="card-head">
      <Mark size={36} />
      {title === null ? null : (
        <div className="card-title">
          <h1 className="page-title">{title}</h1>
          {among
            .filter((other) => other !== title)
            .map((other) => (
              <span key={other} className="page-title" aria-hidden="true">
                {other}
              </span>
            ))}
        </div>
      )}
    </div>
  );
}
