import { casesFile } from './cases';
import { fileBadges, filePaths, filePathsIn, filesNamed, shortPaths } from './names/files';
import { defaultModels, listTimes, optionLabels, timesAgo } from './names/lists';
import { nowPhrases, stepKinds, stepObjects } from './names/steps';

casesFile('names', 'Small rules that give a thing its name: a step, a file, a choice, a time.', {
  stepKinds,
  stepObjects,
  nowPhrases,
  filesNamed,
  fileBadges,
  optionLabels,
  defaultModels,
  listTimes,
  timesAgo,
  filePaths,
  filePathsIn,
  shortPaths,
});
