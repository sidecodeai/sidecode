/** The change an edit would make, drawn from what its tool was given. */
import { editPatch } from '../../../src/features/chat/cards/editPatch';

interface Question {
  readonly name: string;
  readonly path: string;
  readonly input: Record<string, unknown>;
  readonly cut?: true;
}

export const editOf = ({ path, input, cut }: Question): object => ({
  change: editPatch(path, input, cut === true) ?? undefined,
});

const drawn: readonly Question[] = [
  {
    name: 'the lines both sides share stand around the change',
    path: 'auth/tokens.py',
    input: { new_string: 'def f():\n    a = 2\n    b = 3\n    return a', old_string: 'def f():\n    a = 1\n    return a' },
  },
  {
    name: 'lines both sides have in the middle are taken out and put in again',
    path: 'a',
    input: { new_string: 'x\nsame\ny', old_string: 'p\nsame\nq' },
  },
  { name: 'a line that is there once more', path: 'a', input: { new_string: 'x\nx', old_string: 'x' } },
  { name: 'words that are the same before and after', path: 'a', input: { new_string: 'x', old_string: 'x' } },
  { name: 'a new file', path: 'a.txt', input: { content: 'one\ntwo\n' } },
  { name: 'a new file whose text has another name', path: 'a.txt', input: { Content: 'one\n', Path: 'a.txt' } },
  { name: 'a new file with nothing in it', path: 'a.txt', input: { content: '' } },
  { name: 'an empty line is a line', path: 'a.txt', input: { content: 'one\n\n' } },
  { name: 'all of it taken out', path: 'a.txt', input: { new_string: '', old_string: 'one' } },
  {
    name: 'several edits',
    path: 'a',
    input: { edits: [{ new_string: 'y', old_string: 'x' }, { new_string: 'q', old_string: 'p' }] },
  },
  {
    name: 'several edits whose words have other names',
    path: 'a',
    input: { edits: [{ newText: 'y', oldText: 'x' }, { newText: 'q', oldText: 'p' }] },
  },
  {
    name: 'the old and the new words go before a whole text',
    path: 'a',
    input: { content: 'not in the patch', new_string: 'y', old_string: 'x' },
  },
  { name: 'a change the device cut says so', path: 'a', input: { content: 'x' }, cut: true },
];

/** A change of which a part is missing would pass for all of it. */
const guesses: readonly Question[] = [
  { name: 'nothing was given', path: 'a', input: {} },
  { name: 'only the file was given', path: 'a', input: { file_path: 'a' } },
  { name: 'the new words are missing', path: 'a', input: { old_string: 'x' } },
  { name: 'there are no edits', path: 'a', input: { edits: [] } },
  { name: 'one of several edits is none', path: 'a', input: { edits: [{ new_string: 'y', old_string: 'x' }, 'cut'] } },
  { name: 'the text is no text', path: 'a', input: { content: ['one', 'two'] } },
];

export const edits: readonly Question[] = [...drawn, ...guesses];
