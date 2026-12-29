import { ask, casesFile } from './cases';
import { atRest } from './now/atRest';
import { atWork } from './now/atWork';
import { lineAtEnd } from './now/line';

casesFile('now', 'The last line of a conversation: what the agent is doing, or what keeps it from going on.', {
  cases: ask([...atWork, ...atRest], lineAtEnd),
});
