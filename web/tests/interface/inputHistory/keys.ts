/** Whether a press of Up or Down is the history's or the caret's. */
import { goesToHistory, type Caret } from '../../../src/stores/inputHistory';

/** What is not said of the caret is not so. */
interface Question extends Partial<Record<keyof Caret, true>> {
  readonly name: string;
  readonly key: 'up' | 'down';
}

export const keys: readonly Question[] = [
  { name: 'up on the only line', key: 'up', first: true, last: true, end: true },
  { name: 'up in the middle of the only line', key: 'up', first: true, last: true },
  { name: 'up on the last of several lines', key: 'up', last: true, end: true },
  { name: 'up on the first of several lines', key: 'up', first: true },
  {
    name: 'up behind an input of several lines that was just shown',
    key: 'up',
    shown: true,
    last: true,
    end: true,
  },
  { name: 'up in it once the caret was moved', key: 'up', shown: true, last: true },
  { name: 'down on the last line', key: 'down', last: true, end: true },
  { name: 'down on the first of several lines', key: 'down', shown: true, first: true },
  { name: 'up with words selected', key: 'up', first: true, last: true, selected: true },
  {
    name: 'up with Shift, Option, Control or Command',
    key: 'up',
    first: true,
    last: true,
    end: true,
    modified: true,
  },
];

export function whoseKey({ name: _, key, ...said }: Question): object {
  const caret: Caret = {
    shown: false,
    first: false,
    last: false,
    end: false,
    selected: false,
    modified: false,
    ...said,
  };
  return { goes: goesToHistory(key, caret) ? 'history' : 'caret' };
}
