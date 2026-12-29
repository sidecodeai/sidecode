import { AskText } from './AskText';
import type { GivenField } from './unsaid';
import { VisibleText } from './VisibleText';

/** What a long value asks for beside its name, in columns: with less its lines are too short to read. */
const READABLE = 24;

/** The room a value asks for beside its name: a short one no more than it takes, a Chinese character two columns. */
const columns = (text: string): number =>
  Math.min(READABLE, text.slice(0, READABLE).replace(/[\u2e80-\uffff]/g, '  ').length);

/**
 * What a tool was given that the card has no words for, each field under the
 * name its agent gave it. Each folds by itself, so a long one hides no other.
 */
export function AskFields({ fields }: { fields: readonly GivenField[] }) {
  if (fields.length === 0) return null;
  return (
    <ul className="ask-fields squircle" dir="ltr">
      {fields.map(({ name, text }, index) => (
        <li key={index}>
          <span className="ask-name">
            <VisibleText text={`${name}:`} />
          </span>
          <div className="ask-value" style={{ flexBasis: `${columns(text)}ch` }}>
            <AskText text={text} />
          </div>
        </li>
      ))}
    </ul>
  );
}
