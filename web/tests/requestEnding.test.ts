import { afterEach, describe, expect, it } from 'vitest';
import {
  answerWords,
  approvalEnding,
  byStyle,
  endingWords,
  namesChoice,
  pickedOptions,
  questionEnding,
} from '../src/features/chat/cards/ending';
import type { ApprovalEvent, QuestionEvent, QuestionSpec } from '../src/protocol/types';
import { useSettings } from '../src/stores/settings';

const options: ApprovalEvent['options'] = [
  { id: 'deny', label: 'Deny', style: 'danger' },
  { id: 'allow_always', label: 'Always allow commands like this', style: 'secondary' },
  { id: 'allow', label: 'Allow', style: 'primary' },
];

const settled = (
  decision: ApprovalEvent['decision'],
  status: ApprovalEvent['status'] = 'resolved',
  offered = options,
): ApprovalEvent => ({
  seq: 1,
  ts: 1,
  kind: 'approval',
  block_id: 'b',
  request_id: 'r',
  tool: 'Bash',
  title: 'ls',
  options: offered,
  status,
  decision,
});

afterEach(() => useSettings.setState({ language: 'en' }));

describe('how an approval ended', () => {
  it.each([
    ['allow', 'remote', 'allowed', 'allow'],
    ['allow_always', 'remote', 'allowed', 'allow_always'],
    ['deny', 'remote', 'refused', 'deny'],
    ['deny', 'terminal', 'byTerminal', 'deny'],
    ['allow', 'policy', 'byPolicy', 'allow'],
    ['elsewhere', 'terminal', 'byTerminal', undefined],
    ['something_new', 'remote', 'answered', undefined],
  ] as const)('%s by %s is %s', (option_id, by, ending, choice) => {
    const ended = approvalEnding(settled({ option_id, by }));
    expect(ended.ending).toBe(ending);
    expect(ended.choice?.id).toBe(choice);
  });

  it('is over without an answer when it expired, or when the device does not say', () => {
    expect(approvalEnding(settled(undefined, 'expired')).ending).toBe('expired');
    expect(approvalEnding(settled(undefined)).ending).toBe('answered');
  });

  it('names the choice where the ending alone does not say which', () => {
    const named = (option_id: string, by: 'remote' | 'terminal'): boolean =>
      namesChoice(approvalEnding(settled({ option_id, by })));
    expect(named('allow', 'remote')).toBe(false);
    expect(named('deny', 'remote')).toBe(false);
    expect(named('allow_always', 'remote')).toBe(true);
    expect(named('allow', 'terminal')).toBe(true);
    expect(named('elsewhere', 'terminal')).toBe(false);
  });

  it('lays the options out from the way to accept to the way to refuse, and keeps the order between', () => {
    const more = [...options, { id: 'session', label: 'For this session', style: 'secondary' as const }];
    expect(byStyle(more).map((o) => o.id)).toEqual(['allow', 'allow_always', 'session', 'deny']);
  });
});

/** How a request ends with that option, however it was drawn: a device's own idea of its look is no proof. */
const endsWith = (id: string) => {
  const looks = (['primary', 'secondary', 'danger'] as const).map((style) => {
    const ended = approvalEnding(settled({ option_id: id, by: 'remote' }, 'resolved', [{ id, label: id, style }]));
    return `${ended.ending}${namesChoice(ended) ? ', named' : ''}`;
  });
  return new Set(looks);
};

describe('what an option did', () => {
  it.each([
    ['the devices', ['allow', 'accept'], ['allow_session', 'allow_always', 'acceptForSession', 'plan_accept_edits', 'plan_manual']],
    ['Grok Build', ['allow-once'], ['allow-always', 'always-allow']],
  ])('is said to allow of the ways %s are known to have for it', (_, plain, further) => {
    for (const id of plain) expect(endsWith(id), id).toEqual(new Set(['allowed']));
    for (const id of further) expect(endsWith(id), id).toEqual(new Set(['allowed, named']));
  });

  it.each([
    ['the devices', ['deny', 'decline', 'reject'], ['cancel', 'plan_keep', 'plan_shorten']],
    ['Grok Build', ['reject-once'], ['reject-always', 'always-reject']],
  ])('is said to refuse of the ways %s are known to have for that', (_, plain, further) => {
    for (const id of plain) expect(endsWith(id), id).toEqual(new Set(['refused']));
    for (const id of further) expect(endsWith(id), id).toEqual(new Set(['refused, named']));
  });

  it.each(['proceed', 'dont_allow', 'allow_unless_asked', 'constructor', ''])(
    'is left to the name of one nobody here knows: %j',
    (id) => {
      expect(endsWith(id)).toEqual(new Set(['chosen, named']));
      expect(endingWords('chosen')).toBe('You answered');
    },
  );
});

describe('how a question ended', () => {
  const question: QuestionSpec = {
    id: 'q',
    prompt: 'Which branch?',
    options: [
      { id: 'main', label: 'main' },
      { id: 'next', label: 'next' },
    ],
    multi: true,
    allow_text: true,
  };
  const event = (fields: Partial<QuestionEvent>): QuestionEvent => ({
    seq: 1,
    ts: 1,
    kind: 'question',
    block_id: 'b',
    request_id: 'r',
    questions: [question],
    status: 'resolved',
    ...fields,
  });

  it('says who answered only as far as the device knows', () => {
    expect(questionEnding(event({ by: 'remote' }))).toBe('answeredByMe');
    expect(questionEnding(event({ by: 'terminal' }))).toBe('byTerminal');
    expect(questionEnding(event({}))).toBe('answered');
    expect(questionEnding(event({ status: 'expired' }))).toBe('expired');
  });

  it('puts the answer in words, in the punctuation of the language', () => {
    expect(answerWords(question, ['main', 'next'])).toBe('main, next');
    expect(answerWords(question, 'a branch of its own')).toBe('a branch of its own');
    expect(answerWords(question, undefined)).toBe('');
    useSettings.setState({ language: 'zh-Hans' });
    expect(answerWords(question, ['main', 'next'])).toBe('main、next');
  });

  it('never says a secret', () => {
    expect(answerWords({ ...question, secret: true }, 'sk-123')).toBe('');
  });

  it('takes typed words for no option, even when they spell its id', () => {
    expect(pickedOptions(question, ['next', 'gone'])).toEqual(['next']);
    expect(pickedOptions(question, 'main')).toEqual([]);
  });
});
