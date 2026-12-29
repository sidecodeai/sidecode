/** The buttons of a request, in the order they are drawn. */
import { byStyle } from '../../../src/features/chat/cards/ending';
import type { ApprovalEvent, ApprovalOption } from '../../../src/protocol/types';
import { words, type Words } from '../bothLanguages';

export interface Button {
  readonly id: string;
  readonly label: Words;
  readonly style: ApprovalOption['style'];
}

/** A settled request has none, as one that offers nothing has none. */
export function buttonsOf(
  { status, options }: ApprovalEvent,
  label: (option: ApprovalOption) => string,
): readonly Button[] | undefined {
  if (status !== 'pending') return undefined;
  return some(byStyle(options).map((option) => ({ id: option.id, label: words(() => label(option)), style: option.style })));
}

/** An empty list has nothing to say, and is not in the file. */
export const some = <T>(list: readonly T[]): readonly T[] | undefined => (list.length === 0 ? undefined : list);
