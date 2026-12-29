import { ask, casesFile } from './cases';
import { blocks } from './rows/blocks';
import { commands } from './rows/commands';
import { rowsDrawn } from './rows/conversation';
import { counts } from './rows/counts';
import { files } from './rows/files';
import { folds } from './rows/folds';
import { grouping, requests } from './rows/grouping';
import { limits } from './rows/limits';
import { otherSteps } from './rows/otherSteps';
import { outcomes } from './rows/outcomes';
import { turns } from './rows/turns';
import { underWay } from './rows/underWay';

const CONVERSATIONS = [
  ...grouping,
  ...blocks,
  ...requests,
  ...underWay,
  ...limits,
  ...counts,
  ...files,
  ...commands,
  ...otherSteps,
  ...outcomes,
];

casesFile('rows', 'What the transcript draws of a conversation, row by row, and what each row of steps says.', {
  cases: ask(CONVERSATIONS, rowsDrawn),
  folds,
  turns,
});
