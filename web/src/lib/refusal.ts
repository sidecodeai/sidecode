/**
 * Why a form was refused: the sentence, and the field it is about. It is said
 * under that field, or at the end of the form when it is about none of them.
 */
import { useCallback, useState } from 'react';

export interface Refusal<Field extends string> {
  text: string;
  field: Field | null;
}

/** What to say at `field`, or at the end of the form for null. Null when there is nothing to say there. */
export function refusedAt<Field extends string>(refusal: Refusal<Field> | null, field: Field | null): string | null {
  return refusal !== null && refusal.field === field ? refusal.text : null;
}

/** A form's last refusal. One about a field goes as soon as what was refused in it is changed. */
export function useRefusal<Field extends string>() {
  const [refusal, refuse] = useState<Refusal<Field> | null>(null);
  const changed = useCallback(
    (...fields: Field[]) => refuse((last) => (last?.field && fields.includes(last.field) ? null : last)),
    [],
  );
  return { refusal, refuse, changed };
}
