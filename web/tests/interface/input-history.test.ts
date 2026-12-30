import { ask, casesFile } from './cases';
import { keys, whoseKey } from './inputHistory/keys';
import { inputsAmong, lists } from './inputHistory/lists';
import { walked, walks } from './inputHistory/walks';

const ABOUT =
  'The inputs of a conversation, walked with the Up and Down keys or picked from a list (docs/DESIGN.md, "The composer"). ' +
  '`lists` says which messages are inputs, `keys` whose a key press is, `walks` what the field holds after each step.';

casesFile('input-history', ABOUT, {
  lists: ask(lists, inputsAmong),
  keys: ask(keys, whoseKey),
  walks: ask(walks, walked),
});
