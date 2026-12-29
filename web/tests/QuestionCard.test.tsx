import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent, devices } from '../mock/fixtures';
import { QuestionCard } from '../src/features/chat/blocks/QuestionCard';
import type { QuestionAnswers, QuestionEvent, QuestionSpec, Session } from '../src/protocol/types';
import { useAnswers } from '../src/stores/answers';
import { useDevices } from '../src/stores/devices';
import { useSessions } from '../src/stores/sessions';
import { useSettings } from '../src/stores/settings';

const device = { ...devices[0]!, agents: [claudeAgent] };
const KEY = `${device.device_id}/ses-1`;

const branch: QuestionSpec = {
  id: 'branch',
  prompt: 'Which branch should this go to?',
  options: [
    { id: 'main', label: 'main', description: 'Ships with the next release' },
    { id: 'next', label: 'next' },
    { id: 'own', label: 'A branch of its own' },
  ],
  multi: false,
  allow_text: false,
};
const checks: QuestionSpec = { ...branch, id: 'checks', prompt: 'Which checks?', multi: true };
const words: QuestionSpec = { ...branch, id: 'words', prompt: 'What should it say?', options: [], allow_text: true };
const secret: QuestionSpec = { ...words, id: 'secret', prompt: 'API key?', secret: true };

const asked = (questions: QuestionSpec[], fields: Partial<QuestionEvent> = {}): QuestionEvent => ({
  seq: 1,
  ts: 1,
  kind: 'question',
  block_id: 'q-1',
  request_id: 'req-q',
  questions,
  status: 'pending',
  ...fields,
});

type Answer = (requestId: string, answers: QuestionAnswers) => Promise<void>;

const element = (event: QuestionEvent, onAnswer: Answer = vi.fn()) => (
  <QuestionCard event={event} sessionKey={KEY} onAnswer={onAnswer} />
);
const draw = (event: QuestionEvent, onAnswer?: Answer) => render(element(event, onAnswer));

const submit = () => screen.getByRole('button', { name: 'Submit' });
const line = () => screen.getByRole('button', { expanded: false });

beforeEach(() => {
  useAnswers.getState().reset();
  useDevices.setState({ devices: [device], loaded: true, error: null, updateErrors: {} });
  useSessions.setState({
    sessions: {
      [KEY]: { session_id: 'ses-1', device_id: device.device_id, agent: 'claude', cwd: '/w' } as Session,
    },
  });
});

afterEach(() => useSettings.setState({ language: 'en' }));

describe('answering', () => {
  it('picks one of several, and only one', async () => {
    const user = userEvent.setup();
    const onAnswer = vi.fn().mockResolvedValue(undefined);
    draw(asked([branch]), onAnswer);
    expect(screen.getByRole('group', { name: 'Claude Code asks' })).toBeInTheDocument();
    expect(screen.getByRole('radiogroup', { name: branch.prompt })).toBeInTheDocument();
    expect(submit()).toBeDisabled();

    await user.click(screen.getByRole('radio', { name: /^main/ }));
    await user.click(screen.getByText('next'));
    expect(screen.getByRole('radio', { name: /^main/ })).not.toBeChecked();
    expect(screen.getByRole('radio', { name: 'next' })).toBeChecked();
    await user.click(submit());
    expect(onAnswer).toHaveBeenCalledExactlyOnceWith('req-q', { branch: ['next'] });
  });

  it('picks any of several where the question allows it', async () => {
    const user = userEvent.setup();
    const onAnswer = vi.fn().mockResolvedValue(undefined);
    draw(asked([checks]), onAnswer);
    expect(screen.getByRole('group', { name: checks.prompt })).toBeInTheDocument();
    for (const name of [/^main/, 'next', 'A branch of its own']) {
      await user.click(screen.getByRole('checkbox', { name }));
    }
    await user.click(screen.getByRole('checkbox', { name: 'next' }));
    await user.click(submit());
    expect(onAnswer).toHaveBeenCalledWith('req-q', { checks: ['main', 'own'] });
  });

  it('takes words of ones own, and masks a secret', async () => {
    const user = userEvent.setup();
    const onAnswer = vi.fn().mockResolvedValue(undefined);
    draw(asked([words, secret]), onAnswer);
    await user.type(screen.getByLabelText(words.prompt), ' Fixed ');
    expect(submit()).toBeDisabled();
    const key = screen.getByLabelText(secret.prompt);
    expect(key).toHaveAttribute('type', 'password');
    expect(key).toHaveAttribute('placeholder', 'Not shown again once sent');
    await user.type(key, 'sk-123');
    await user.click(submit());
    expect(onAnswer).toHaveBeenCalledWith('req-q', { words: 'Fixed', secret: 'sk-123' });
  });

  it('keeps everything that was filled in when the answer did not go', async () => {
    const user = userEvent.setup();
    draw(asked([branch, words]), vi.fn().mockRejectedValue(new Error('offline')));
    await user.click(screen.getByRole('radio', { name: 'next' }));
    await user.type(screen.getByLabelText(words.prompt), 'Fixed');
    await user.click(submit());
    await waitFor(() => expect(submit()).toBeEnabled());
    expect(screen.getByRole('radio', { name: 'next' })).toBeChecked();
    expect(screen.getByLabelText(words.prompt)).toHaveValue('Fixed');
  });
});

describe('a settled question', () => {
  it.each([
    ['remote', 'You answered'],
    ['terminal', 'Answered in the terminal'],
    [undefined, 'Answered'],
  ] as const)('answered by %s is one line with the answer and the question', (by, ending) => {
    draw(asked([branch], { status: 'resolved', by, answers: { branch: ['next'] } }));
    expect(line()).toHaveTextContent(`${ending} · next · ${branch.prompt}`);
    expect(screen.queryByRole('group')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Submit' })).not.toBeInTheDocument();
  });

  it('opens to every option, the answer marked and none of them to press', async () => {
    const user = userEvent.setup();
    draw(asked([branch], { status: 'resolved', by: 'remote', answers: { branch: ['next'] } }));
    await user.click(line());
    expect(screen.getByText('Ships with the next release')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'next' })).toBeChecked();
    for (const option of screen.getAllByRole('radio')) expect(option).toBeDisabled();
  });

  it('counts the questions where there were several, and opens to the words typed', async () => {
    const user = userEvent.setup();
    const answers = { checks: ['main', 'next'], words: 'Fixed\nfor good' };
    draw(asked([checks, words], { status: 'resolved', by: 'remote', answers }));
    expect(line()).toHaveTextContent('You answered · main, next, Fixed for good · 2 questions');
    await user.click(line());
    expect(document.querySelector('.question-typed')?.textContent).toBe('Fixed\nfor good');
  });

  it('never says a secret again', async () => {
    const user = userEvent.setup();
    const { rerender, container } = draw(asked([secret]));
    await user.type(screen.getByLabelText(secret.prompt), 'sk-123');
    rerender(element(asked([secret], { status: 'resolved', by: 'remote', answers: { secret: 'sk-123' } })));
    await user.click(line());
    expect(container.innerHTML).not.toContain('sk-123');
    expect(useAnswers.getState().drafts['req-q']).toBeUndefined();
  });

  it('says in Chinese what became of it', () => {
    useSettings.setState({ language: 'zh-Hans' });
    draw(asked([checks], { status: 'resolved', by: 'remote', answers: { checks: ['main', 'next'] } }));
    expect(line()).toHaveTextContent(`你回答了 · main、next · ${checks.prompt}`);
  });

  it('says when nobody has to answer any more', () => {
    draw(asked([branch], { status: 'expired' }));
    expect(line()).toHaveTextContent(`No longer needed · ${branch.prompt}`);
  });
});
