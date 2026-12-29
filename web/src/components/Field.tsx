/**
 * What a form is made of, on a page or in a dialog: a field with its label over
 * it, under it what it asks for and, when what is in it was refused, a red edge
 * and the reason.
 */
import {
  useId,
  useLayoutEffect,
  useRef,
  type InputHTMLAttributes,
  type ReactNode,
  type Ref,
} from 'react';
import { cx } from '../lib/cx';

interface Props extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  /** What it asks for, under it. */
  note?: string;
  /** Why what is in it was refused. Where that is the note itself, it is said once. */
  error?: string | null;
  /** It was refused together with another field, under which the reason is said for both. */
  refused?: boolean;
  /** A button on the field's own line. */
  beside?: ReactNode;
  ref?: Ref<HTMLInputElement>;
}

export function Field({ label, note, error = null, refused = false, beside, id, className, ...input }: Props) {
  const ownId = useId();
  const fieldId = id ?? ownId;
  const errorId = `${fieldId}-error`;
  const noteId = `${fieldId}-note`;
  const noted = note !== undefined && note !== error;
  const box = (
    <input
      {...input}
      id={fieldId}
      className={cx('field', className)}
      aria-invalid={refused || error !== null ? true : undefined}
      aria-describedby={cx(error !== null && errorId, noted && noteId) || undefined}
    />
  );
  return (
    <div className="form-field">
      <label className="label" htmlFor={fieldId}>
        {label}
      </label>
      {beside ? (
        <div className="form-line">
          {box}
          {beside}
        </div>
      ) : (
        box
      )}
      <FormError id={errorId} text={error} />
      {noted ? (
        <p id={noteId} className="field-note">
          {note}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Why a form was refused: under a field, or at the form's end when it is about none of them. A
 * dialog with more in it than the window has room for scrolls, so the reason comes into sight as it
 * is said: the button that was pressed stays where it is, below what scrolls.
 */
export function FormError({ id, text }: { id?: string; text: string | null }) {
  const line = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    line.current?.scrollIntoView({ block: 'nearest' });
  }, [text]);
  return text === null ? null : (
    <p ref={line} id={id} className="form-error" role="alert">
      {text}
    </p>
  );
}
