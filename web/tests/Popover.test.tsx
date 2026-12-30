/**
 * How a panel and the rows of its menu are drawn. jsdom lays nothing out, so the
 * numbers are read from the stylesheet, and what it hangs on from the markup.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { createRef } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Menu, Popover, type MenuOption, type PopoverHandle } from '../src/components/Popover';
import { resized, stubResizeObserver } from './resizes';

const sheet = (...path: string[]): string =>
  readFileSync(join(process.cwd(), 'src', ...path), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');

const popover = sheet('components', 'popover.css');
const tokens = sheet('styles', 'tokens.css');

/** The body of the first rule that opens with this selector at the start of a line. */
const rule = (selector: string): string =>
  popover.slice(popover.indexOf(`\n${selector} {`)).split('}')[0] ?? '';

const px = (body: string, property: string): number =>
  Number(new RegExp(`(?:^|\\s)${property}: (\\d+)px;`).exec(body)?.[1]);

describe('the panel of a popover', () => {
  it('nests its rows in its corner', () => {
    const panel = rule('.popover-panel');
    const row = rule('.menu-item');
    expect(px(panel, '--r')).toBe(22);
    expect(px(row, 'border-radius')).toBe(px(panel, '--r') - px(panel, 'padding'));
    expect(px(row, 'min-height')).toBe(34);
  });

  it('writes what cannot be taken back in the colour of a failure', () => {
    expect(rule('.menu .menu-item.danger-text .menu-label')).toMatch(/color: var\(--state-fail-text\);/);
  });

  it('opens within 120 ms, and at once for a reader who asked for less motion', () => {
    expect(rule('.popover-panel')).toMatch(/animation: rc-pop var\(--dur-fast\)/);
    const [usual, reduced] = [...tokens.matchAll(/--dur-fast: (\d+)ms;/g)].map((match) => Number(match[1]));
    expect(usual).toBeLessThanOrEqual(120);
    expect(reduced).toBe(0);
  });

  describe('while it is open', () => {
    /** Where what it hangs on stands in the window, and how tall that is. */
    let anchor: { bottom: number; height: number };

    beforeEach(() => {
      anchor = { bottom: 700, height: 48 };
      stubResizeObserver();
      vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
        const { bottom, height } = this.classList.contains('popover-root') ? anchor : { bottom: 100, height: 100 };
        return { left: 100, right: 300, width: 200, top: bottom - height, bottom, height } as DOMRect;
      });
      render(
        <div data-testid="dock">
          <Popover label="Plan" side="top">
            {() => 'the panel'}
          </Popover>
        </div>,
      );
      fireEvent.click(screen.getByRole('button'));
    });

    afterEach(() => {
      vi.restoreAllMocks();
      vi.unstubAllGlobals();
    });

    /** How far the foot of the panel is over what it hangs on. */
    const gap = (): number =>
      anchor.bottom -
      anchor.height -
      (window.innerHeight - Number.parseFloat(screen.getByText('the panel').style.bottom));

    it('stays over what it hangs on when that grows', () => {
      expect(gap()).toBe(6);
      anchor.height += 34;
      resized(document.querySelector('.popover-root')!);
      expect(gap()).toBe(6);
    });

    it('stays over what it hangs on when that keeps its size and is pushed by what grows beside it', () => {
      anchor.bottom -= 34;
      resized(screen.getByTestId('dock'));
      expect(gap()).toBe(6);
    });
  });
});

describe('a panel that something else opens (A82)', () => {
  const handle = createRef<PopoverHandle>();
  const trigger = () => screen.getByRole('button', { name: 'Plan' });
  const row = () => screen.getByRole('button', { name: /^row/ });
  const opener = () => screen.getByRole('textbox');

  beforeEach(() => {
    render(
      <>
        <input />
        <Popover ref={handle} label="Plan">
          {(close, fromElsewhere) => (
            <button type="button" onClick={close}>
              {fromElsewhere ? 'row, takes the keys' : 'row'}
            </button>
          )}
        </Popover>
      </>,
    );
    act(() => handle.current?.openFrom(opener()));
  });

  it('is told so, and gives the focus back to what opened it', () => {
    expect(row()).toHaveTextContent('row, takes the keys');
    row().focus();
    fireEvent.click(row());
    expect(document.querySelector('.popover-panel')).toBeNull();
    expect(opener()).toHaveFocus();
  });

  it('gives it back there on Escape too', () => {
    row().focus();
    fireEvent.keyDown(row(), { key: 'Escape' });
    expect(opener()).toHaveFocus();
  });

  it('is the trigger’s again when that is pressed', () => {
    fireEvent.click(trigger());
    expect(document.querySelector('.popover-panel')).toBeNull();
    fireEvent.click(trigger());
    expect(row()).toHaveTextContent(/^row$/);
    row().focus();
    fireEvent.click(row());
    expect(trigger()).toHaveFocus();
  });

  it('chooses nothing for an Enter that is still held from before', () => {
    expect(fireEvent.keyDown(row(), { key: 'Enter', repeat: true })).toBe(false);
    expect(fireEvent.keyDown(row(), { key: 'Enter' })).toBe(true);
  });
});

describe('a list to choose from', () => {
  it('marks the chosen row with a check, which every row has room for', () => {
    render(
      <Menu
        label="Plan"
        ariaLabel="Permission mode"
        value="plan"
        options={[
          { id: 'ask', label: 'Ask' },
          { id: 'plan', label: 'Plan' },
        ]}
        onSelect={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole('button'));

    const list = screen.getByRole('listbox', { name: 'Permission mode' });
    expect(list).toHaveClass('menu');
    expect(screen.getByRole('option', { selected: true })).toHaveClass('menu-item', 'selected');
    expect(screen.getByRole('option', { selected: false })).not.toHaveClass('selected');

    const check = rule('.menu-item.selected::after');
    expect(check).toMatch(/mask: var\(--check\);/);
    expect(px(rule(".menu[role='listbox'] .menu-item"), 'padding-right')).toBeGreaterThan(
      px(check, 'right') + px(check, 'width'),
    );
  });

  const menu = (options: MenuOption[] | null) => (
    <Menu label="Plan" ariaLabel="Permission mode" value="plan" options={options} onSelect={vi.fn()} />
  );

  it('cannot be opened with nothing in it', () => {
    render(menu([]));
    expect(screen.getByRole('button')).toBeDisabled();
  });

  it('opens at a press made while it was still being read once it is there, and not after another press', () => {
    const { rerender } = render(menu(null));
    const trigger = screen.getByRole('button');
    fireEvent.click(trigger);
    expect(document.querySelector('.popover-panel')).toBeNull();
    expect(trigger).toHaveAttribute('aria-expanded', 'false');

    rerender(menu([{ id: 'plan', label: 'Plan' }]));
    expect(screen.getByRole('listbox', { name: 'Permission mode' })).toBeInTheDocument();
    expect(trigger).toHaveAttribute('aria-expanded', 'true');

    rerender(menu(null));
    fireEvent.pointerDown(document.body);
    rerender(menu([{ id: 'plan', label: 'Plan' }]));
    expect(screen.queryByRole('listbox')).toBeNull();
  });
});
