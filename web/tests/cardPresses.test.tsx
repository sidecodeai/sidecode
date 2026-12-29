/**
 * Requests that wait one under the other. The one that is settled closes into a line, and the next
 * comes up to where the pointer still is, so the second half of a double click must not decide on
 * that. The wait begins with the closing, however long after the press it comes.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ApprovalCard } from '../src/features/chat/blocks/ApprovalCard';
import { PlanCard } from '../src/features/chat/blocks/PlanCard';
import { QuestionCard } from '../src/features/chat/blocks/QuestionCard';
import type { ApprovalEvent, QuestionEvent } from '../src/protocol/types';
import { pressClock } from './pressClock';

const KEY = 'dev-mac/ses-1';

const approval = (id: string, fields: Partial<ApprovalEvent> = {}): ApprovalEvent => ({
  seq: 1,
  ts: 1,
  kind: 'approval',
  block_id: id,
  request_id: id,
  tool: 'Bash',
  tool_kind: 'shell',
  title: `rm ${id}`,
  input: { command: `rm ${id}` },
  status: 'pending',
  options: [
    { id: 'allow', label: 'Allow', style: 'primary' },
    { id: 'deny', label: 'Deny', style: 'danger' },
  ],
  ...fields,
});

const plan = approval('plan', {
  approval_kind: 'plan',
  title: 'Plan ready: Add retries',
  input: { plan: '# Add retries' },
  options: [
    { id: 'plan_manual', label: 'Yes, manually approve edits', style: 'primary' },
    { id: 'plan_keep', label: 'No, keep planning', style: 'danger' },
  ],
});

const question: QuestionEvent = {
  seq: 1,
  ts: 1,
  kind: 'question',
  block_id: 'question',
  request_id: 'question',
  status: 'pending',
  questions: [
    { id: 'q', prompt: 'Which branch?', options: [{ id: 'main', label: 'main' }], multi: false, allow_text: false },
  ],
};

const settled = (event: ApprovalEvent, by: 'remote' | 'terminal' = 'remote'): ApprovalEvent => ({
  ...event,
  status: 'resolved',
  decision: { option_id: 'allow', by },
});

const onDecide = vi.fn();
const onAnswer = vi.fn();
/** Which requests were decided on, in that order. */
const decided = (): unknown[] => onDecide.mock.calls.map(([request]) => request);

/** The cards of a conversation, one of each kind behind the approvals where `all` are asked for. */
const cards = (approvals: ApprovalEvent[], { all = false, asked = question } = {}) => (
  <>
    {approvals.map((event) => (
      <ApprovalCard key={event.block_id} event={event} sessionKey={KEY} onDecide={onDecide} />
    ))}
    {all ? <PlanCard event={plan} sessionKey={KEY} onDecide={onDecide} /> : null}
    {all ? <QuestionCard event={asked} sessionKey={KEY} onAnswer={onAnswer} /> : null}
  </>
);
const [one, two] = [approval('one'), approval('two')];
const allow = (request: string): HTMLElement => {
  const waiting = screen.getAllByRole('group').find((group) => group.textContent.includes(`rm ${request}`));
  return within(waiting!).getByRole('button', { name: 'Allow' });
};

beforeEach(() => {
  onDecide.mockReset().mockResolvedValue(undefined);
  onAnswer.mockReset().mockResolvedValue(undefined);
});
afterEach(() => vi.restoreAllMocks());

describe('when a card has closed', () => {
  it('the next takes no press for a moment, and then it does', async () => {
    const user = userEvent.setup();
    const { later } = pressClock();
    const { rerender } = render(cards([one, two]));
    await user.click(allow('one'));
    rerender(cards([settled(one), two]));
    await user.click(allow('two'));
    expect(decided()).toEqual(['one']);

    later();
    await user.click(allow('two'));
    expect(decided()).toEqual(['one', 'two']);
  });

  it.each(['remote', 'terminal'] as const)('the moment begins there, however late that was, decided by %s', async (by) => {
    const user = userEvent.setup();
    const { later } = pressClock();
    const { rerender } = render(cards([one, two]));
    await user.click(allow('one'));
    later();
    rerender(cards([settled(one, by), two]));
    await user.click(allow('two'));
    expect(decided()).toEqual(['one']);
  });

  it('one that comes right after takes none either', async () => {
    const user = userEvent.setup();
    pressClock();
    const { rerender } = render(cards([one]));
    rerender(cards([settled(one)]));
    rerender(cards([settled(one), two]));
    await user.click(allow('two'));
    expect(decided()).toEqual([]);
  });

  it('it is the same whatever the next one asks', async () => {
    const user = userEvent.setup();
    const { later } = pressClock();
    const { rerender } = render(cards([one], { all: true }));
    await user.click(screen.getByRole('radio', { name: 'main' }));
    rerender(cards([settled(one)], { all: true }));
    await user.click(screen.getByRole('button', { name: 'No, keep planning' }));
    await user.click(screen.getByRole('button', { name: 'Submit' }));
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(onAnswer).not.toHaveBeenCalled();

    later();
    await user.click(screen.getByRole('button', { name: 'Submit' }));
    expect(onAnswer).toHaveBeenCalledOnce();
  });

  it('it is the same whatever that card asked', async () => {
    const user = userEvent.setup();
    pressClock();
    const { rerender } = render(cards([one], { all: true }));
    rerender(cards([one], { all: true, asked: { ...question, status: 'resolved', answers: { q: ['main'] } } }));
    await user.click(allow('one'));
    expect(decided()).toEqual([]);
  });

  it('what a card only opens is free at any time', async () => {
    const user = userEvent.setup();
    pressClock();
    const long = approval('two', { input: { command: 'rm two', timeout: 5000 } });
    const { rerender } = render(cards([one, long]));
    rerender(cards([settled(one), long]));
    await user.click(screen.getByRole('button', { name: 'Details' }));
    expect(screen.getByRole('button', { name: 'Details' })).toHaveAttribute('aria-expanded', 'true');
  });
});

describe('while no card closes', () => {
  it('two that are both in sight can be decided on one right after the other', async () => {
    const user = userEvent.setup();
    pressClock();
    render(cards([one, two]));
    await user.click(allow('one'));
    await user.click(allow('two'));
    expect(decided()).toEqual(['one', 'two']);
  });

  it('one that was settled before it was drawn keeps nobody waiting', async () => {
    const user = userEvent.setup();
    pressClock();
    render(cards([settled(one), two]));
    await user.click(allow('two'));
    expect(decided()).toEqual(['two']);
  });

  it('a card takes one press after another', async () => {
    const user = userEvent.setup();
    pressClock();
    render(<PlanCard event={plan} sessionKey={KEY} onDecide={onDecide} />);
    await user.click(screen.getByRole('button', { name: 'No, keep planning' }));
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await user.click(screen.getByRole('button', { name: 'Yes, manually approve edits' }));
    expect(onDecide).toHaveBeenCalledExactlyOnceWith('plan', 'plan_manual', undefined);
  });
});
