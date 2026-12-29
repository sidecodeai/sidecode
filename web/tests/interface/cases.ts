/**
 * The files in `fixtures/interface/`: questions about what the interface shows,
 * and the answers this app gives (`fixtures/interface/README.md` has every field).
 *
 * A test here fails where a file and this app disagree. When the app is right,
 * `UPDATE_INTERFACE_CASES=1 npx vitest run tests/interface` writes the files anew.
 */
import './utc';
import { describe, expect, it } from 'vitest';
import { outOfOrder } from './inputs';
import { fileKept, HOW } from './kept';
import { printed } from './print';

/** A case as its file has it. */
interface Written {
  readonly name: string;
  readonly args?: readonly unknown[];
}

/** A question with its answer, which is worked out by the test that is named after it. */
export interface Case {
  readonly title: string;
  readonly answered: () => Written;
}

type Lists = Readonly<Record<string, readonly Case[]>>;

/** The questions, in the order of the file, and what answers each of them. */
export function ask<Question extends Written>(
  questions: readonly Question[],
  answer: (question: Question) => object,
): Case[] {
  return questions.map((question) => ({
    title: titleOf(question),
    // As a file has it: what is undefined is not there.
    answered: once(() => JSON.parse(JSON.stringify({ ...question, ...answer(question) })) as Written),
  }));
}

/** A case is compared by itself and as a part of its file, and worked out for the first of them. */
function once<T>(work: () => T): () => T {
  let done: { readonly result: T } | undefined;
  return () => (done ??= { result: work() }).result;
}

const titleOf = ({ name, args }: Written): string =>
  args === undefined ? name : `${name}(${args.map((arg) => JSON.stringify(arg)).join(', ')})`;

/** Holds `<file>.json` to the lists of cases, or writes it anew when it is asked to. */
export function casesFile(file: string, about: string, lists: Lists): void {
  const text = fileKept(file, () => print(about, lists));
  const kept = JSON.parse(text) as Record<string, Written[] | undefined>;

  describe(`fixtures/interface/${file}.json`, () => {
    for (const [list, cases] of Object.entries(lists)) {
      describe(list, () => compare(cases, kept[list] ?? []));
    }

    it('has the keys of what a tool was given in order', () => {
      expect(outOfOrder(kept)).toEqual([]);
    });

    it('has these cases in this order and no others, printed the way they always are', () => {
      expect(text, HOW).toBe(print(about, lists));
    });
  });
}

function print(about: string, lists: Lists): string {
  const written = Object.entries(lists).map(([list, cases]) => [list, cases.map(({ answered }) => answered())]);
  return printed({ about, ...Object.fromEntries(written) });
}

function compare(cases: readonly Case[], kept: readonly Written[]): void {
  const byTitle = new Map(kept.map((one) => [titleOf(one), one]));
  for (const { title, answered } of cases) {
    it(title, () => expect(byTitle.get(title), HOW).toEqual(answered()));
  }

  it('gives every case a name of its own', () => {
    const titles = cases.map(({ title }) => title);
    expect(titles.filter((title, index) => titles.indexOf(title) !== index)).toEqual([]);
  });
}
