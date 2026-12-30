/** What the field holds after each step of a walk through the inputs. */
import {
  draftBack,
  newerInput,
  olderInput,
  stepTo,
  walkEnded,
  type PastInput,
  type WalkedField,
} from '../../../src/stores/inputHistory';

type Step =
  | { readonly do: 'older' | 'newer' | 'send' | 'leave' }
  | { readonly do: 'write'; readonly words: string }
  | { readonly do: 'take'; readonly id: string };

interface Question {
  readonly name: string;
  readonly inputs: readonly PastInput[];
  readonly field: string;
  readonly steps: readonly Step[];
}

const THREE: readonly PastInput[] = [
  { id: 'm1', text: 'fix the flaky test' },
  { id: 'm2', text: '修复登录页\n然后跑一遍测试' },
  { id: 'm3', text: '/compact' },
];
const TWICE: readonly PastInput[] = [
  { id: 'm1', text: 'run the tests' },
  { id: 'm2', text: 'continue' },
  { id: 'm3', text: 'continue' },
  { id: 'm4', text: 'ship it' },
];

const older = { do: 'older' } as const;
const newer = { do: 'newer' } as const;
const send = { do: 'send' } as const;
const leave = { do: 'leave' } as const;
const write = (words: string): Step => ({ do: 'write', words });
const take = (id: string): Step => ({ do: 'take', id });

const walk = (name: string, field: string, steps: readonly Step[], inputs = THREE): Question => ({
  name,
  inputs,
  field,
  steps,
});

export const walks: readonly Question[] = [
  walk('up goes back one at a time and stays at the oldest', '', [older, older, older, older]),
  walk('down comes forward again and ends at the empty field', '', [older, older, newer, newer, newer]),
  walk('what was being written comes back behind the newest', 'half a thou', [older, older, newer, newer]),
  walk(
    'the same words sent twice in a row are one step, both ways',
    '',
    [older, older, older, newer, newer, newer],
    TWICE,
  ),
  walk('a change stays at its place until something is sent', '', [
    older,
    older,
    write('修复登录页'),
    older,
    newer,
    newer,
    newer,
    older,
  ]),
  walk('each place keeps its own change, and the draft its words', 'mine', [
    older,
    write('/compact keep the API'),
    older,
    write('only the tests'),
    newer,
    newer,
    older,
    older,
  ]),
  walk('an emptied field starts again from the newest, and its place forgets the emptying', '', [
    older,
    older,
    write(''),
    older,
    older,
  ]),
  walk('down in an emptied field goes to the draft', 'mine', [older, older, write(' '), newer]),
  walk('sending what was shown empties the field', '', [older, send, older]),
  walk('sending brings back what was being written', 'half a thou', [
    older,
    write('/compact now'),
    send,
    older,
    newer,
  ]),
  walk('leaving an unchanged input keeps the draft', 'half a thou', [older, older, leave]),
  walk('leaving a changed one with no draft keeps the change', '', [older, write('/compact now'), leave]),
  walk('leaving a changed one over a draft keeps both', 'half a thou', [older, write('/compact now'), leave]),
  walk('a row of the list is a place like any other', 'half a thou', [take('m1'), newer, newer, newer]),
  walk("up in a conversation without inputs is the caret's", 'words', [older, newer], []),
  walk("down while nothing is shown is the caret's", 'words', [newer]),
];

/** The field after a step, or null where the key was not the history's. */
function after(step: Step, field: WalkedField, inputs: readonly PastInput[]): WalkedField | null {
  switch (step.do) {
    case 'older':
      return olderInput(field, inputs);
    case 'newer':
      return newerInput(field, inputs);
    case 'write':
      return { ...field, text: step.words };
    case 'take':
      return stepTo(field, inputs.find(({ id }) => id === step.id) as PastInput);
    case 'send':
      return draftBack(field);
    case 'leave':
      return walkEnded(field);
  }
}

export function walked({ inputs, field: words, steps }: Question): object {
  let field: WalkedField = { text: words, walk: null };
  return {
    steps: steps.map((step) => {
      const next = after(step, field, inputs);
      const isKey = step.do === 'older' || step.do === 'newer';
      field = next ?? field;
      return { ...step, ...(isKey && next !== null ? { used: true } : {}), field: field.text };
    }),
  };
}
