import { ask, casesFile } from './cases';
import { asked, askedOf } from './patches/asked';
import { files, filesOf } from './patches/files';
import { inputOf, inputs } from './patches/inputs';
import { lines, linesOf } from './patches/lines';

casesFile('patches', 'What the details of a step show: the lines of a patch, the files of a change, and what a tool was given.', {
  lines: ask(lines, linesOf),
  files: ask(files, filesOf),
  asked: ask(asked, askedOf),
  inputs: ask(inputs, inputOf),
});
