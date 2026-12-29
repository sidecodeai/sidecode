/** Why a message was refused stands over the field with its words, until the person changes them. */
import { changesReturned } from '../../../src/stores/returned';

interface Question {
  readonly name: string;
  /** What refused sends brought back in front, as the draft remembers it. */
  readonly returned?: string;
  /** What a refused slash command brought back behind newer words. */
  readonly command?: string;
  /** What the field says before the change, and after it. */
  readonly field: string;
  readonly next: string;
}

const BACK = 'fix the flaky test';
const NEWER = 'what does CI say?';
const NEWER_STILL = 'what does CI say now?';
const COMMAND = '/compact keep the plan';
const behind = (...pieces: string[]): string => pieces.join('\n\n');

export const reason: readonly Question[] = [
  { name: 'what came back, written on in its last line', returned: BACK, field: BACK, next: `${BACK} and the slow one` },
  { name: 'what came back, written on behind an empty line', returned: BACK, field: BACK, next: behind(BACK, NEWER) },
  { name: 'what came back, with another letter in its middle', returned: BACK, field: BACK, next: 'fix the Flaky test' },
  { name: 'what came back, with something in front of it', returned: BACK, field: BACK, next: `please ${BACK}` },
  { name: 'what came back, without its last letter', returned: '修复测试', field: '修复测试', next: '修复测' },
  { name: 'what came back, all of it taken out', returned: BACK, field: BACK, next: '' },
  {
    name: 'what came back, its last sign grown into another by what was written on',
    returned: '修复测试 👍',
    field: '修复测试 👍',
    next: '修复测试 👍🏽',
  },
  { name: 'newer words behind what came back', returned: BACK, field: behind(BACK, NEWER), next: behind(BACK, NEWER_STILL) },
  { name: 'newer words, what came back having been changed before', returned: BACK, field: NEWER, next: NEWER_STILL },
  { name: 'newer words, nothing having come back', field: NEWER, next: NEWER_STILL },
  { name: 'newer words in front of a command', command: COMMAND, field: behind(NEWER, COMMAND), next: behind(NEWER_STILL, COMMAND) },
  { name: 'a command behind newer words', command: COMMAND, field: behind(NEWER, COMMAND), next: behind(NEWER, '/compact') },
  { name: 'a command behind newer words, written on', command: COMMAND, field: behind(NEWER, COMMAND), next: behind(NEWER, `${COMMAND} alone`) },
];

export const outlasts = ({ returned, command, field, next }: Question): object => ({
  stays: !changesReturned({ text: field, returned: returned ?? null, returnedCommand: command ?? null }, next),
});
