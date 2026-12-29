import { ask, casesFile } from './cases';
import { composerAt } from './composer/moment';
import { ofATerminal } from './composer/ofATerminal';
import { ofTheDevice } from './composer/ofTheDevice';
import { outlasts, reason } from './composer/reason';
import { comesBack, refused } from './composer/refused';

const ABOUT =
  'What the empty field says, what its round button does, what can be asked of the session, where a refused message goes, and how long the reason stays.';

casesFile('composer', ABOUT, {
  cases: ask([...ofTheDevice, ...ofATerminal], composerAt),
  refused: ask(refused, comesBack),
  reason: ask(reason, outlasts),
});
