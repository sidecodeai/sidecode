/** Questions an agent asks, and the answers they got. */
import type { QuestionEvent, QuestionSpec } from '../../../src/protocol/types';
import { numbered, question } from '../events';
import type { Question } from './questions';

const BRANCH: QuestionSpec = {
  id: 'branch',
  prompt: 'Which branch should this go to?',
  options: [
    { id: 'main', label: 'main', description: 'Ships with the next release' },
    { id: 'own', label: 'A branch of its own' },
  ],
  multi: false,
  allow_text: true,
};
const CHECKS: QuestionSpec = {
  id: 'checks',
  prompt: 'Which checks\nshould run?',
  options: [
    { id: 'lint', label: 'Lint' },
    { id: 'unit', label: 'Unit tests' },
    { id: 'e2e', label: 'End to end' },
  ],
  multi: true,
  allow_text: false,
};
const NOTE: QuestionSpec = { id: 'note', prompt: 'What should the release note say?', options: [], multi: false, allow_text: true };
const CODE: QuestionSpec = { ...NOTE, id: 'code', prompt: 'What is the code?', secret: true };

const asked = (name: string, questions: QuestionSpec[], fields: Partial<QuestionEvent> = {}, who = 'Claude Code'): Question => ({
  name,
  event: numbered(question('b', { questions, ...fields }))[0] as QuestionEvent,
  who,
});

const answered = (name: string, questions: QuestionSpec[], answers: QuestionEvent['answers'], more: Partial<QuestionEvent> = {}): Question =>
  asked(name, questions, { status: 'resolved', by: 'remote', answers, ...more });

export const ofQuestions: readonly Question[] = [
  asked('a question that waits', [BRANCH], {}, 'Codex'),
  answered('an option that was picked', [BRANCH], { branch: ['own'] }),
  answered('answered in the terminal', [BRANCH], { branch: ['main'] }, { by: 'terminal' }),
  asked('answered, and nobody says by whom', [BRANCH], { status: 'resolved', answers: { branch: ['main'] } }),
  answered('several options of a question that has two lines', [CHECKS], { checks: ['lint', 'e2e'] }),
  answered('several questions, one of them answered in words that were typed', [CHECKS, NOTE], {
    checks: ['unit'],
    note: 'The clock\nno longer jumps',
  }),
  answered('of several questions one that was not answered', [BRANCH, NOTE], { note: 'Fixed' }),
  answered('words that spell the id of an option pick none', [BRANCH], { branch: 'main' }),
  answered('an option the question does not have is said and not picked', [CHECKS], { checks: ['unit', 'smoke'] }),
  answered('a secret is never said', [CODE], { code: 'open sesame' }),
  answered('a secret among others is left out', [BRANCH, CODE], { branch: ['main'], code: 'open sesame' }),
  asked('answered, by a device that does not say what', [BRANCH], { status: 'resolved', by: 'terminal' }),
  asked('no longer needed', [BRANCH], { status: 'expired' }),
];
