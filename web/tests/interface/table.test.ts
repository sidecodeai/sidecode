import { describe, expect, it } from 'vitest';
import { stringTables } from '../../src/strings';
import { fileKept, HOW } from './kept';
import { printed } from './print';
import { type Group, keysIn } from './stringKeys';

/** What `words.json` and `app-commands.json` ask for key by key, and what only the web app says. */
const LEFT_OUT = [
  ...['list', 'quota', 'steps', 'bar', 'subagents', 'compose', 'approvals', 'start', 'labels.option'],
  'appCommands',
  ...['connect', 'connectedApps'],
];

const isShared = (name: string): boolean => !LEFT_OUT.some((group) => name.startsWith(`${group}.`));

const KEYS = keysIn(stringTables.en as unknown as Group, stringTables['zh-Hans'] as unknown as Group).filter(
  ([name]) => isShared(name),
);

type Table = Readonly<Record<string, unknown>>;

const WORDS: Table = Object.fromEntries(KEYS.filter(([, { en }]) => typeof en === 'string'));
const FUNCTIONS = KEYS.filter(([, { en }]) => typeof en === 'function').map(([name]) => name);

const print = (): string =>
  printed({
    about: 'The plain words the apps share, key by key, in both languages of the interface.',
    words: WORDS,
    functions: FUNCTIONS,
  });

const groupOf = (name: string): string => name.replace(/\..*/, '');
const inGroup = (group: string, table: Table): Table =>
  Object.fromEntries(Object.entries(table).filter(([name]) => groupOf(name) === group));

const text = fileKept('table', print);
const kept = JSON.parse(text) as { readonly words?: Table; readonly functions?: readonly string[] };

describe('fixtures/interface/table.json', () => {
  for (const group of new Set(Object.keys(WORDS).map(groupOf))) {
    it(group, () => expect(inGroup(group, kept.words ?? {}), HOW).toEqual(inGroup(group, WORDS)));
  }

  it('names the keys that take something', () => {
    expect(kept.functions, HOW).toEqual(FUNCTIONS);
  });

  it('has these keys in the order of the table and no others, printed the way they always are', () => {
    expect(text, HOW).toBe(print());
  });
});
