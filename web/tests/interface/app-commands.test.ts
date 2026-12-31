import { describe, expect, it } from 'vitest';
import { appCommands, TERMINAL_ONLY } from '../../src/features/chat/appCommands';
import { goesWhen, goesWhere, lists, rowsFor, sends, turns } from './appCommands/cases';
import { inBoth } from './bothLanguages';
import { ask, type Case } from './cases';
import { fileKept, HOW } from './kept';
import { printed } from './print';

const ABOUT =
  "What a draft that begins with a slash offers and does, where the app has commands of its own beside the device's.";

/** The table, with the words of both languages in each of its rows. */
function commandsInBoth(): object[] {
  const { en, 'zh-Hans': chinese } = inBoth(appCommands);
  return en.map(({ name, does, argument, description }, at) => ({
    name,
    does,
    ...(argument === undefined ? {} : { argument: { en: argument, 'zh-Hans': chinese[at]?.argument } }),
    description: { en: description, 'zh-Hans': chinese[at]?.description },
  }));
}

const cases: Readonly<Record<'lists' | 'sends' | 'turns', readonly Case[]>> = {
  lists: ask(lists, rowsFor),
  sends: ask(sends, goesWhere),
  turns: ask(turns, goesWhen),
};
const answers = (one: readonly Case[]) => one.map(({ answered }) => answered());

const print = (): string =>
  printed({
    about: ABOUT,
    commands: commandsInBoth(),
    terminalOnly: TERMINAL_ONLY,
    lists: answers(cases.lists),
    sends: answers(cases.sends),
    turns: answers(cases.turns),
  });

const text = fileKept('app-commands', print);
const kept = JSON.parse(text) as Readonly<Record<string, readonly { readonly name: string }[] | undefined>>;

describe('fixtures/interface/app-commands.json', () => {
  it('has the commands in their order', () => {
    expect(kept.commands, HOW).toEqual(commandsInBoth());
  });

  it('has the names that only a terminal knows', () => {
    expect(kept.terminalOnly, HOW).toEqual(TERMINAL_ONLY);
  });

  describe.each(['lists', 'sends', 'turns'] as const)('%s', (list) => {
    it.each(cases[list].map(({ title, answered }) => [title, answered] as const))('%s', (title, answered) => {
      expect(kept[list]?.find(({ name }) => name === title), HOW).toEqual(answered());
    });
  });

  it('has these cases in this order and no others, printed the way they always are', () => {
    expect(text, HOW).toBe(print());
  });
});
