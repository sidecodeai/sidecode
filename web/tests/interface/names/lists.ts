/** What stands beside a name: when a row last moved or how long ago that was, and a choice the device offers. */
import { ask } from '../cases';
import { listTime, relativeAgo } from '../../../src/lib/format';
import { defaultModelLabel, optionLabel } from '../../../src/lib/optionLabel';
import { words } from '../bothLanguages';

/** A day of December 2026. The 23rd is a Wednesday. */
const december = (day: number, hour: number, minute = 0, second = 0): number =>
  Date.UTC(2026, 11, day, hour, minute, second);
const NOW = december(23, 14);

export const listTimes = ask(
  [
    { name: 'half a minute ago', at: december(23, 13, 59, 30), now: NOW },
    { name: 'less than a minute ago, by a little', at: december(23, 13, 59, 10), now: NOW },
    { name: 'minutes ago', at: december(23, 13, 54), now: NOW },
    { name: 'less than an hour ago, by a little', at: december(23, 13, 0, 6), now: NOW },
    { name: 'hours ago', at: december(23, 11), now: NOW },
    { name: 'at the beginning of a day that is almost over', at: december(23, 0), now: december(23, 23, 59) },
    { name: 'a few hours ago, before midnight', at: december(22, 23), now: december(23, 1, 30) },
    { name: 'more hours ago, before midnight', at: december(22, 18), now: december(23, 1, 30) },
    { name: 'yesterday', at: december(22, 16), now: NOW },
    { name: 'two days ago', at: december(21, 9), now: NOW },
    { name: 'six days ago', at: december(17, 9), now: NOW },
    { name: 'the same day a week ago', at: december(16, 23), now: NOW },
    { name: 'earlier in the month', at: december(3, 9), now: NOW },
    { name: 'last year', at: Date.UTC(2025, 5, 30, 9), now: NOW },
    { name: 'later than now, by a clock that runs ahead', at: december(23, 15), now: NOW },
  ],
  ({ at, now }) => ({ text: words(() => listTime(at, now)) }),
);

export const timesAgo = ask(
  [
    { name: 'half a minute ago', at: december(23, 13, 59, 30), now: NOW },
    { name: 'a minute ago', at: december(23, 13, 59), now: NOW },
    { name: 'less than an hour ago, by a little', at: december(23, 13, 0, 20), now: NOW },
    { name: 'an hour ago', at: december(23, 13), now: NOW },
    { name: 'two hours ago and most of a third', at: december(23, 11, 10), now: NOW },
    { name: 'less than a day ago, by a little', at: december(22, 14, 0, 20), now: NOW },
    { name: 'yesterday', at: december(22, 9), now: NOW },
    { name: 'two days ago', at: december(21, 9), now: NOW },
    { name: 'less than a week ago, by a little', at: december(16, 14, 0, 20), now: NOW },
    { name: 'a week ago', at: december(16, 14), now: NOW },
    { name: 'later than now, by a clock that runs ahead', at: december(23, 15), now: NOW },
  ],
  ({ at, now }) => ({ text: words(() => relativeAgo(at, now)) }),
);

export const optionLabels = ask(
  [
    { name: 'a button', label: 'Allow for this session' },
    { name: 'a button Grok Build has a name of its own for', label: 'Yes' },
    { name: 'a permission mode', label: 'Ask before edits' },
    { name: 'an effort', label: 'Extra high' },
    { name: 'a model', label: 'Opus' },
    { name: "an option in an agent's own words", label: 'Yes, and always allow npm' },
    { name: 'a label in small letters, which is another one', label: 'allow once' },
    { name: 'a label that is Chinese already', label: '允许' },
    { name: 'a word that is in no table', label: 'constructor' },
    { name: 'no label at all', label: '' },
  ],
  ({ label }) => ({ text: words(() => optionLabel(label)) }),
);

export const defaultModels = ask(
  [
    { name: 'a device that does not know which model it is', label: 'Default' },
    { name: 'the model it stands for', label: 'Default (Opus 5.6)' },
    { name: 'a word that is in no table', label: 'Automatic (Opus 5.6)' },
    { name: 'no label at all', label: '' },
  ],
  ({ label }) => ({ text: words(() => defaultModelLabel(label)) }),
);
