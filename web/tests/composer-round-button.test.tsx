/**
 * The round button in a conversation's composer (`docs/DESIGN.md` § "The
 * composer"): it sends what is held, and with nothing held it stops the turn that
 * is under way. Its rule alone is in composerState.test.ts and the guard's in
 * usePressGuard.test.tsx; here are the two on a page, and the menu that keeps Stop
 * in reach while the button is something else.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { claudeAgent } from '../mock/fixtures';
import { Composer } from '../src/features/chat/Composer';
import type { AttachmentDraft } from '../src/features/chat/attachments';
import type { AgentInfo, QuestionEvent, Session, SessionState } from '../src/protocol/types';
import { useDrafts } from '../src/stores/drafts';
import { sessionKey } from '../src/stores/sessions';
import { strings } from '../src/strings';
import { composerField as field } from './composerField';
import { pressClock } from './pressClock';

const session: Session = {
  session_id: 'ses-1',
  device_id: 'dev-1',
  agent: 'claude',
  title: 'Fix flaky auth test',
  cwd: '/Users/me/dev/gateway',
  git: null,
  state: 'running',
  state_detail: null,
  origin: 'remote',
  control: 'remote',
  model: 'claude-sonnet-4-5',
  permission_mode: 'default',
  effort: 'high',
  created_at: 1,
  updated_at: 2,
  last_seq: 0,
  archived: false,
  turn: null,
  todos: null,
  usage: null,
  queued: 0,
};

const KEY = sessionKey(session.device_id, session.session_id);

const FILE: AttachmentDraft = { name: 'trace.log', mime: 'text/plain', size: 4, data_base64: 'AAAA' };

const QUESTION = {
  seq: 4,
  ts: 1,
  kind: 'question',
  block_id: 'q-block',
  request_id: 'req-1',
  status: 'pending',
  questions: [{ id: 'q1', prompt: 'Which branch?', options: [], multi: false, allow_text: true }],
} as unknown as QuestionEvent;

interface Shown {
  state?: SessionState;
  control?: Session['control'];
  agent?: AgentInfo;
  question?: QuestionEvent | null;
  stopping?: boolean;
}

function setup(first: Shown = {}) {
  const onSend = vi.fn().mockResolvedValue(undefined);
  const onStop = vi.fn();
  const page = (shown: Shown) => (
    <Composer
      session={{
        ...session,
        state: shown.state ?? 'running',
        control: shown.control ?? 'remote',
      }}
      agent={shown.agent ?? claudeAgent}
      deviceOnline
      queue={[]}
      sttEnabled={false}
      question={shown.question ?? null}
      onSend={onSend}
      onAnswer={vi.fn().mockResolvedValue(undefined)}
      onSetOption={vi.fn()}
      onRemoveQueued={vi.fn()}
      onTakeover={vi.fn()}
      stopping={shown.stopping ?? false}
      onStop={onStop}
    />
  );
  const view = render(page(first));
  return {
    onSend,
    onStop,
    user: userEvent.setup(),
    show: (next: Shown) => view.rerender(page(next)),
  };
}

const round = () => document.querySelector<HTMLElement>('.round-btn')!;
const more = () => screen.queryByRole('button', { name: strings.compose.more });
const menu = () =>
  [...document.querySelectorAll('.menu .menu-item')].map((item) => item.textContent);

afterEach(() => {
  vi.restoreAllMocks();
});

describe('what the round button does', () => {
  it('stops the turn while nothing is typed, sends once something is, and stops again', async () => {
    const { user, onStop } = setup();
    const button = round();
    expect(button).toHaveAccessibleName(strings.compose.stop);
    expect(button).toHaveAttribute('data-tone', 'ink');
    await user.click(button);
    expect(onStop).toHaveBeenCalledOnce();

    await user.type(field(), 'and lint');
    // One button through all of it, so the focus never has to look for it.
    expect(round()).toBe(button);
    expect(button).toHaveAccessibleName(strings.compose.send);

    await user.clear(field());
    expect(button).toHaveAccessibleName(strings.compose.stop);
  });

  it.each(['needs_approval', 'needs_input'] as const)(
    'steps back in %s, where the card is what the page is about, and still stops',
    async (state) => {
      const { user, onStop } = setup({ state });
      expect(round()).toHaveAttribute('data-tone', 'quiet');
      await user.click(round());
      expect(onStop).toHaveBeenCalledOnce();
    },
  );

  it('is Send at rest while nothing runs and nothing is typed', () => {
    setup({ state: 'idle' });
    expect(round()).toHaveAccessibleName(strings.compose.send);
    expect(round()).toHaveAttribute('data-tone', 'quiet');
    expect(round()).toBeDisabled();
  });

  it('sends a file on its own, but answers no question with one', () => {
    useDrafts.getState().addAttachments(KEY, [FILE]);
    const { show } = setup();
    expect(round()).toHaveAccessibleName(strings.compose.send);
    expect(round()).toBeEnabled();

    show({ state: 'needs_input', question: QUESTION });
    expect(round()).toHaveAccessibleName(strings.compose.stop);
  });
});

describe('a press that belongs to the one before it', () => {
  it('sends once on a double click, and does not stop the turn it was sent into', async () => {
    const clock = pressClock();
    const { user, onSend, onStop } = setup();
    await user.type(field(), 'and lint');

    await user.dblClick(round());
    expect(onSend).toHaveBeenCalledOnce();
    expect(round()).toHaveAccessibleName(strings.compose.stop);
    expect(onStop).not.toHaveBeenCalled();

    clock.later();
    await user.click(round());
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('holds a key pressed twice back the same way', async () => {
    const clock = pressClock();
    const { user, onSend, onStop } = setup();
    await user.type(field(), 'and lint');
    act(() => round().focus());

    await user.keyboard('{Enter}{Enter}');
    expect(onSend).toHaveBeenCalledOnce();
    expect(round()).toHaveFocus();
    expect(onStop).not.toHaveBeenCalled();

    clock.later();
    await user.keyboard('{Enter}');
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('stops nothing with the key that is still held from Send', async () => {
    const clock = pressClock();
    const { user, onSend, onStop } = setup();
    await user.type(field(), 'and lint');
    act(() => round().focus());
    await user.keyboard('{Enter>}');
    expect(onSend).toHaveBeenCalledOnce();
    expect(round()).toHaveAccessibleName(strings.compose.stop);

    clock.later();
    // A browser clicks the button again for every repeat, unless it is told not to.
    if (fireEvent.keyDown(round(), { key: 'Enter', repeat: true })) fireEvent.click(round());
    expect(onStop).not.toHaveBeenCalled();
    // Any other key held on it does what it does everywhere: Tab goes on to the next control.
    expect(fireEvent.keyDown(round(), { key: 'Tab', repeat: true })).toBe(true);

    await user.keyboard('{/Enter}{Enter}');
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('holds the press back when the turn starts under it, a moment after Send', async () => {
    const clock = pressClock();
    const { user, onStop, show } = setup({ state: 'idle' });
    await user.type(field(), 'run the tests');
    await user.click(round());
    show({ state: 'running' });

    await user.click(round());
    expect(onStop).not.toHaveBeenCalled();
    clock.later();
    await user.click(round());
    expect(onStop).toHaveBeenCalledOnce();
  });
});

describe('a Stop on its way', () => {
  it('says so and takes no second press until the turn has ended', async () => {
    const { user, onStop, show } = setup({ stopping: true });
    expect(round()).toHaveAccessibleName(strings.compose.stopping);
    expect(round()).toHaveAttribute('aria-busy', 'true');
    await user.click(round());
    expect(onStop).not.toHaveBeenCalled();

    show({ state: 'idle' });
    expect(round()).toHaveAccessibleName(strings.compose.send);
    expect(round()).not.toHaveAttribute('aria-busy');
  });

  it('is said in the menu too, once something is typed', async () => {
    const { user, onStop } = setup({ stopping: true });
    await user.type(field(), 'and lint');
    expect(more()?.querySelector('.spinner')).not.toBeNull();
    await user.click(more()!);
    expect(menu()).toEqual([strings.compose.now, strings.compose.stopping]);
    await user.click(screen.getByRole('button', { name: strings.compose.stopping }));
    expect(onStop).not.toHaveBeenCalled();
  });
});

describe('the menu beside Send', () => {
  it('is there only while the round button is not Stop itself', async () => {
    const { user } = setup();
    expect(more()).toBeNull();
    await user.type(field(), 'and lint');
    expect(more()).toBeInTheDocument();
    await user.clear(field());
    expect(more()).toBeNull();
  });

  it('interrupts with the draft, or stops and keeps it', async () => {
    const { user, onSend, onStop } = setup();
    await user.type(field(), 'and lint');
    await user.click(more()!);
    expect(menu()).toEqual([strings.compose.now, strings.compose.stop]);

    await user.click(screen.getByRole('button', { name: strings.compose.stop }));
    expect(onStop).toHaveBeenCalledOnce();
    expect(menu()).toEqual([]);
    expect(field()).toHaveValue('and lint');

    await user.click(more()!);
    await user.click(screen.getByRole('button', { name: strings.compose.now }));
    expect(onSend).toHaveBeenCalledWith('and lint', [], 'interrupt');
  });

  it('has Stop alone while the words answer a question', async () => {
    const { user } = setup({ state: 'needs_input', question: QUESTION });
    await user.type(field(), 'main');
    expect(round()).toHaveAccessibleName(strings.compose.sendAnswer);
    await user.click(more()!);
    expect(menu()).toEqual([strings.compose.stop]);
  });

  it('is not drawn where the device can neither interrupt nor stop', async () => {
    const { user } = setup({
      control: 'shared',
      agent: { ...claudeAgent, shared_interrupt: false },
    });
    await user.type(field(), 'and lint');
    expect(more()).toBeNull();
  });
});
