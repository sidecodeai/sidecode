import { ask, casesFile } from './cases';
import { accessOf, permissions } from './requests/access';
import { approvalOf } from './requests/approvals';
import { editOf, edits } from './requests/edits';
import { ofAccess } from './requests/ofAccess';
import { ofCommands } from './requests/ofCommands';
import { ofEndings } from './requests/ofEndings';
import { ofFiles } from './requests/ofFiles';
import { ofNotes } from './requests/ofNotes';
import { ofPlans } from './requests/ofPlans';
import { ofQuestions } from './requests/ofQuestions';
import { ofTools } from './requests/ofTools';
import { planOf } from './requests/plans';
import { questionOf } from './requests/questions';
import { commandOf, commands, joined, joinedOf } from './requests/shellWords';
import { runsOf, texts } from './requests/visible';

casesFile('requests', 'What the card of a request says and shows, and what is told of it once it is settled.', {
  approvals: ask([...ofCommands, ...ofFiles, ...ofTools, ...ofAccess, ...ofNotes, ...ofEndings], approvalOf),
  plans: ask(ofPlans, planOf),
  questions: ask(ofQuestions, questionOf),
  commands: ask(commands, commandOf),
  joined: ask(joined, joinedOf),
  access: ask(permissions, accessOf),
  edits: ask(edits, editOf),
  visible: ask(texts, runsOf),
});
