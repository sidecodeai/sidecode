/**
 * A step on several files is titled by the first of them and a count of the
 * others, "src/a.py +2 more" (PROTOCOL.md 5.5). Nobody would say it like that,
 * so the two are taken apart here, and the string tables put them into words.
 */
import { strings } from '../strings';
import { isFileKind, type StepKind } from './steps';

export interface FilesNamed {
  /** The path of the first, or the whole title where it counts no others. */
  readonly first: string;
  /** How many there are besides. */
  readonly more: number;
}

/** What is known of the files: a title, and what the call was given where that is at hand. */
export interface Titled {
  readonly title: string;
  readonly input?: Readonly<Record<string, unknown>>;
  readonly diff?: { readonly path: string };
}

const COUNTED = /^(.+) \+([1-9]\d*) more$/;

export function filesNamed(kind: StepKind, about: Titled): FilesNamed {
  const [, first, more] = COUNTED.exec(about.title) ?? [];
  if (first === undefined || !isFileKind(kind) || isOneName(about)) return { first: about.title, more: 0 };
  return { first, more: Number(more) };
}

/** "a.py and 2 more", or the first alone where there are no others. */
export const andMore = (first: string, more: number): string =>
  more === 0 ? first : strings.steps.andMore(first, more);

/**
 * A file may be called "notes +2 more" itself. The path or the command the call
 * was given then has all of that in it, and a count is in neither.
 */
function isOneName({ title, input, diff }: Titled): boolean {
  return withoutEscapes(JSON.stringify([input, diff?.path])).includes(withoutEscapes(title));
}

/** A shell writes the name as "notes\ +2\ more", and JSON escapes that once more. */
const withoutEscapes = (text: string): string => text.replaceAll('\\', '');
