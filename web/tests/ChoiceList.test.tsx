/**
 * The keys of the list that a composer's word opens (`ChoiceList.tsx`): the permission modes and the models.
 * That a command or a press opens it is in `app-commands.test.tsx` and `OptionPickers.test.tsx`.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createEvent, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ChoiceList } from '../src/features/chat/ChoiceList';

const MODES = [
  { id: 'ask', label: 'Ask' },
  { id: 'edits', label: 'Edits' },
  { id: 'plan', label: 'Plan' },
];
const onChoose = vi.fn();
const onPage = vi.fn();
const onParent = vi.fn();

const list = (chosen: string | null, takesFocus = false) =>
  render(
    <div onKeyDown={onParent}>
      <input aria-label="field" />
      <ChoiceList label="Mode" options={MODES} chosen={chosen} takesFocus={takesFocus} onChoose={onChoose} />
      <div className="overlay">
        <input aria-label="name" />
      </div>
    </div>,
  );
const field = () => screen.getByRole('textbox', { name: 'field' });

/** Presses `key` where the focus is, and says what has it after that. */
function press(key: string, held: KeyboardEventInit = {}): string | null | undefined {
  fireEvent.keyDown(document.activeElement!, { key, ...held });
  return document.activeElement?.textContent;
}

beforeEach(() => {
  vi.clearAllMocks();
  document.addEventListener('keydown', onPage);
});
afterEach(() => document.removeEventListener('keydown', onPage));

describe('the list of a word', () => {
  it('is gone through with the arrow keys and round its ends, which choose nothing', () => {
    list('edits', true);
    expect(document.activeElement).toHaveTextContent('Edits');

    expect(['ArrowDown', 'ArrowDown', 'ArrowDown'].map((key) => press(key))).toEqual(['Plan', 'Ask', 'Edits']);
    expect(['ArrowUp', 'ArrowUp', 'ArrowUp'].map((key) => press(key))).toEqual(['Ask', 'Plan', 'Edits']);
    expect(['End', 'Home'].map((key) => press(key))).toEqual(['Plan', 'Ask']);
    expect(onChoose).not.toHaveBeenCalled();
  });

  it('has these keys to itself', () => {
    list('ask', true);
    for (const key of ['ArrowDown', 'ArrowUp', 'Home', 'End']) {
      const event = createEvent.keyDown(document.activeElement!, { key });
      fireEvent(document.activeElement!, event);
      expect(event.defaultPrevented, key).toBe(true);
    }
    expect(onParent).not.toHaveBeenCalled();
    expect(onPage).not.toHaveBeenCalled();

    // Every other key is the page's, and so is one with a modifier.
    press('Tab');
    expect(press('ArrowUp', { altKey: true })).toBe('Plan');
    expect(onPage).toHaveBeenCalledTimes(2);
  });

  it('chooses the option it is on with Enter or Space', async () => {
    const user = userEvent.setup();
    list('ask', true);
    await user.keyboard('{ArrowDown}{Enter}');
    expect(onChoose).toHaveBeenLastCalledWith('edits');
    await user.keyboard('{ArrowDown} ');
    expect(onChoose).toHaveBeenLastCalledWith('plan');
    expect(onChoose).toHaveBeenCalledTimes(2);
  });

  it.each([
    ['ArrowDown', 'edits', 'Edits'],
    ['ArrowUp', 'edits', 'Edits'],
    ['ArrowDown', null, 'Ask'],
    ['ArrowUp', null, 'Plan'],
    ['Home', 'edits', 'Ask'],
    ['End', 'edits', 'Plan'],
  ])('is entered by %s from the field, with %s chosen, at %s', (key, chosen, first) => {
    list(chosen);
    field().focus();
    expect(press(key)).toBe(first);
  });

  it('leaves the keys of a dialog over it alone', () => {
    list('edits');
    const name = screen.getByRole('textbox', { name: 'name' });
    name.focus();
    press('Home');
    expect(name).toHaveFocus();
    expect(onPage).toHaveBeenCalledOnce();
  });

  it('lets go of them with itself', () => {
    list('edits').unmount();
    fireEvent.keyDown(document.body, { key: 'ArrowDown' });
    expect(onPage).toHaveBeenCalledOnce();
  });
});
