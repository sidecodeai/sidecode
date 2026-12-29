import { ask, casesFile } from './cases';
import { whatIsLeftOf } from './quota/answer';
import { whatIsLeft } from './quota/whatIsLeft';
import { whichAccounts } from './quota/whichAccounts';

casesFile('quota', 'What the accounts on a computer have left: the rings beside the session list, and the panel they open.', {
  cases: ask([...whichAccounts, ...whatIsLeft], whatIsLeftOf),
});
