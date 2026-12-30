/**
 * The model card and the permission mode without a session behind them, which is
 * how a session that does not exist yet is given its options. What they do under
 * a conversation's field is `Composer.test.tsx`.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { OptionPickers, type PickedOptions } from '../src/features/chat/OptionPickers';
import { useSettings } from '../src/stores/settings';
import { strings } from '../src/strings';
import { claudeAgent, codexAgent } from '../mock/fixtures';
import type { AgentInfo, SharedSettingKey } from '../src/protocol/types';
import { labelled } from './choice';
import { resized, stubResizeObserver } from './resizes';

const NOTHING: PickedOptions = { model: null, effort: null, speed: null, permission_mode: null };

const pickers = (
  agent: AgentInfo | null,
  value: PickedOptions,
  canSet: (key: SharedSettingKey) => boolean = () => true,
) => {
  const onSet = vi.fn();
  render(
    <OptionPickers agentId={agent?.agent ?? 'pi'} agent={agent} value={value} canSet={canSet} onSet={onSet} />,
  );
  return onSet;
};

const card = () => screen.getByRole('button', { name: labelled(strings.composer.modelCard) });

afterEach(() => {
  useSettings.setState({ language: 'en' });
});

describe('the option pickers', () => {
  it('read the permission mode first, then the model, and its effort in a part of its own', () => {
    pickers(claudeAgent, {
      model: 'claude-opus-4-1',
      effort: 'high',
      speed: null,
      permission_mode: 'plan',
    });

    expect(screen.getAllByRole('button').map((button) => button.textContent)).toEqual([
      'Plan mode',
      'Opus 4.1 · High',
    ]);
    // `composerWord.css` drops the second part whole where the row is too narrow for it.
    const parts = card().querySelectorAll('.composer-word-text > span');
    expect([...parts].map((part) => part.textContent)).toEqual(['Opus 4.1', ' · High']);
  });

  it('name what is chosen and hand back only what changed', async () => {
    const onSet = pickers(claudeAgent, {
      model: 'claude-opus-4-1',
      effort: 'high',
      speed: null,
      permission_mode: 'plan',
    });
    expect(card()).toHaveTextContent('Opus 4.1 · High');

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) }));
    await user.click(screen.getByRole('option', { name: 'Auto-accept edits' }));

    expect(onSet).toHaveBeenCalledExactlyOnceWith({ permission_mode: 'acceptEdits' });
  });

  // The word keeps the focus, or the field does, and the name goes with its card, so nothing has it then.
  it('have the arrow keys at work in a list that a press opened, from what is chosen', async () => {
    const onSet = pickers(claudeAgent, { ...NOTHING, model: 'claude-opus-4-1', permission_mode: 'plan' });
    const user = userEvent.setup();
    const chosen = () => screen.getByRole('option', { selected: true });

    screen.getByRole('button', { name: labelled(strings.composer.permissionMode) }).focus();
    await user.keyboard('{Enter}');
    expect(chosen()).not.toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(chosen()).toHaveFocus();
    await user.keyboard('{Escape}');

    await user.click(card());
    await user.click(screen.getByRole('button', { name: labelled(strings.composer.model) }));
    expect(document.body).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(chosen()).toHaveFocus();
    await user.keyboard('{Home}{Enter}');
    expect(onSet).toHaveBeenCalledExactlyOnceWith({ model: claudeAgent.models[0]!.id });
  });

  // The table's word is what is read; the id is what the device is asked for.
  it('say a mode, an effort and a tier in the reader’s language, and a model in its own', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    const onSet = pickers(
      {
        ...claudeAgent,
        permission_modes: [{ id: 'plan', label: 'Plan mode' }],
        speeds: [{ id: 'priority', label: 'Fast' }],
      },
      { model: 'claude-opus-4-1', effort: 'high', speed: 'priority', permission_mode: null },
    );

    expect(card()).toHaveAccessibleName(
      strings.a11y.choice(strings.composer.modelCard, 'Opus 4.1 · 高 · 快速'),
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) }));
    await user.click(screen.getByRole('option', { name: '计划模式' }));
    expect(onSet).toHaveBeenCalledExactlyOnceWith({ permission_mode: 'plan' });
  });

  // A maker may call a model what a device calls a mode; its Default is the device's word.
  it('leave a model the name its maker gave it, whatever that reads like', async () => {
    useSettings.setState({ language: 'zh-Hans' });
    const models = [
      { id: 'default', label: 'Default' },
      { id: 'openrouter/auto', label: 'Auto' },
    ];
    pickers({ ...claudeAgent, models }, { ...NOTHING, model: 'openrouter/auto' });

    expect(card()).toHaveTextContent(/^Auto$/);
    const user = userEvent.setup();
    await user.click(card());
    await user.click(screen.getByRole('button', { name: labelled(strings.composer.model) }));
    expect(screen.getAllByRole('option').map((option) => option.textContent)).toEqual(['默认', 'Auto']);
  });

  it('are named for the agent and the setting while nothing is chosen', () => {
    pickers(codexAgent, NOTHING);

    expect(card()).toHaveTextContent('Codex');
    expect(screen.getByRole('button', { name: labelled(strings.composer.permissionMode) })).toHaveTextContent(
      strings.composer.permissionMode,
    );
  });

  it('draw nothing for an agent whose lists are not known', () => {
    pickers(null, NOTHING);

    expect(screen.queryAllByRole('button')).toEqual([]);
    expect(screen.queryAllByRole('note')).toEqual([]);
  });

  it('show a setting the device cannot change and leave the others live', () => {
    pickers(
      claudeAgent,
      { model: 'claude-opus-4-1', effort: 'high', speed: null, permission_mode: 'plan' },
      (key) => key !== 'permission_mode',
    );

    expect(card()).toBeEnabled();
    expect(
      screen.getByRole('note', {
        name: strings.composer.setInTerminal(strings.composer.permissionMode, 'Plan mode'),
      }),
    ).toBeInTheDocument();
  });
});

/**
 * The second part of a word that has no room wraps out of sight. Were it still
 * laid out there, the word would keep the width of both (`wordFit.ts`,
 * `composerWord.css`). jsdom lays nothing out, so the test says where it stands.
 */
describe('a word too long for its row', () => {
  let room = true;

  beforeEach(() => {
    room = true;
    stubResizeObserver();
    vi.spyOn(HTMLElement.prototype, 'offsetTop', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      // Not drawn at all while the mark is on, so asking then would say it fits.
      const drawn = this.parentElement?.matches('.composer-word-text:not([data-cut])') ?? false;
      return drawn && this.previousElementSibling !== null && !room ? 20 : 0;
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('is marked for as long as its second part has no room', () => {
    const row = (effort: string) => (
      <div className="composer-box">
        <OptionPickers
          agentId="claude"
          agent={claudeAgent}
          value={{ model: 'claude-opus-4-1', effort, speed: null, permission_mode: 'plan' }}
          canSet={() => true}
          onSet={vi.fn()}
        />
      </div>
    );
    const view = render(row('low'));
    const box = document.querySelector('.composer-box')!;
    const [mode, model] = [...document.querySelectorAll('.composer-word-text')];
    expect(model).not.toHaveAttribute('data-cut');

    room = false;
    resized(box);
    expect(model).toHaveAttribute('data-cut');
    expect(mode).not.toHaveAttribute('data-cut');
    resized(box);
    expect(model).toHaveAttribute('data-cut');

    // The page's typeface came, or another word was chosen: either may make room.
    room = true;
    resized(model!.firstElementChild!);
    expect(model).not.toHaveAttribute('data-cut');
    room = false;
    view.rerender(row('high'));
    expect(model).toHaveAttribute('data-cut');
  });
});
