/**
 * What a menu owes the keyboard (`menuKeys.ts`), whatever its items are: a command, a link, a
 * choice that is on or off, or one of several. An item that cannot be used is passed over.
 */
import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { focusFirstItem, moveMenuFocus } from '../src/components/menuKeys';

function menu(): HTMLElement {
  render(
    <ul role="menu">
      <li role="none">
        <button role="menuitem">Rename</button>
      </li>
      <li role="none">
        <button role="menuitemcheckbox" aria-checked={false}>
          Show every step
        </button>
      </li>
      <li role="none">
        <button role="menuitem" disabled>
          Unavailable
        </button>
      </li>
      <li role="none">
        <button role="menuitemradio" aria-checked>
          English
        </button>
      </li>
      <li role="none">
        <a role="menuitem" href="/settings">
          Settings
        </a>
      </li>
    </ul>,
  );
  return screen.getByRole('menu');
}

/** Presses `key` in the menu, and says which item has focus after it. */
function press(key: string, panel: HTMLElement): string | null | undefined {
  expect(moveMenuFocus({ key, preventDefault: vi.fn() }, panel)).toBe(true);
  return document.activeElement?.textContent;
}

describe('the arrow keys', () => {
  it('go through items of every kind and round the end, past one that is disabled', () => {
    const panel = menu();
    focusFirstItem(panel);

    const walked = [1, 2, 3, 4].map(() => press('ArrowDown', panel));

    expect(walked).toEqual(['Show every step', 'English', 'Settings', 'Rename']);
  });

  it('go back the same way', () => {
    const panel = menu();
    focusFirstItem(panel);

    const walked = [1, 2, 3, 4].map(() => press('ArrowUp', panel));

    expect(walked).toEqual(['Settings', 'English', 'Show every step', 'Rename']);
  });
});

it('goes through what its owner calls the items, from the one that is selected', () => {
  render(
    <ul role="listbox">
      {['Ask', 'Edits', 'Plan', 'Auto'].map((mode) => (
        <li key={mode} role="none">
          <button role="option" aria-selected={mode === 'Edits'} disabled={mode === 'Plan'}>
            {mode}
          </button>
        </li>
      ))}
    </ul>,
  );
  const list = screen.getByRole('listbox');
  const walked = ['ArrowDown', 'ArrowDown', 'ArrowDown', 'ArrowUp'].map((key) => {
    expect(moveMenuFocus({ key, preventDefault: vi.fn() }, list, '[role="option"]:not(:disabled)')).toBe(true);
    return document.activeElement?.textContent;
  });
  expect(walked).toEqual(['Edits', 'Auto', 'Ask', 'Auto']);
});

it('leaves a key it has no use for to the owner', () => {
  const preventDefault = vi.fn();

  expect(moveMenuFocus({ key: 'Tab', preventDefault }, menu())).toBe(false);
  expect(preventDefault).not.toHaveBeenCalled();
});
