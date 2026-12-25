/**
 * The overlays' focus handling (`Modal.tsx`, shared by `Modal`, `Drawer` and
 * `ConfirmDialog`): focus goes to the first field when one opens and back to
 * where it was when it closes, Escape closes only the top one, and a parent
 * that re-renders — handing a new `onClose` every time, as any inline arrow
 * does — moves nothing. An effect that depended on `onClose` would be torn down
 * and set up again by each of those renders, giving focus back to the opener and
 * then to the first field in the middle of what the person is typing, and ending
 * an input method's composition, in every dialog. Tab does not leave the one on
 * top (`keepTabIn.ts`).
 */
import { useState, type ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ConfirmDialog, Drawer, Modal } from '../src/components/Modal';
import { Menu } from '../src/components/Popover';

afterEach(() => {
  vi.restoreAllMocks();
});

const field = (): HTMLInputElement => screen.getByRole('textbox', { name: 'Field' });

describe('opening and closing', () => {
  /** A page with a button that opens a dialog around one field. */
  function Page() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button type="button" onClick={() => setOpen(true)}>
          Open
        </button>
        <Modal open={open} onClose={() => setOpen(false)} title="Dialog">
          <input aria-label="Field" />
        </Modal>
      </>
    );
  }

  it('puts focus in the first field, and gives it back where it was when it closes', async () => {
    render(<Page />);
    const opener = screen.getByRole('button', { name: 'Open' });

    await userEvent.click(opener);
    expect(field()).toHaveFocus();
    expect(document.body.style.overflow).toBe('hidden');

    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
    expect(document.body.style.overflow).toBe('');
  });
});

describe('a parent that re-renders', () => {
  const dialog = (onClose: () => void) => (
    <Modal open onClose={onClose} title="Dialog">
      <input aria-label="Field" />
    </Modal>
  );

  it('does not move focus out of the field, or the caret in it, however often it does', async () => {
    const { rerender } = render(dialog(() => undefined));
    await userEvent.type(field(), 'abcdef');
    field().setSelectionRange(2, 2);
    const focus = vi.spyOn(HTMLElement.prototype, 'focus');

    // Each one is a new function, as an inline arrow is on every render.
    for (let i = 0; i < 3; i += 1) rerender(dialog(() => undefined));

    expect(focus).not.toHaveBeenCalled();
    expect(field()).toHaveFocus();
    expect(field()).toHaveValue('abcdef');
    expect(field().selectionStart).toBe(2);
    expect(field().selectionEnd).toBe(2);
  });

  it('does the same for a drawer', async () => {
    const drawer = (onClose: () => void) => (
      <Drawer open onClose={onClose} title="Drawer">
        <input aria-label="Field" />
      </Drawer>
    );
    const { rerender } = render(drawer(() => undefined));
    await userEvent.type(field(), 'abc');
    const focus = vi.spyOn(HTMLElement.prototype, 'focus');

    rerender(drawer(() => undefined));

    expect(focus).not.toHaveBeenCalled();
    expect(field()).toHaveFocus();
  });

  it('does the same for a confirmation, which is a modal around two buttons', async () => {
    const confirm = (onClose: () => void) => (
      <ConfirmDialog
        open
        title="Sure?"
        body="Really."
        confirmLabel="Yes"
        onConfirm={() => undefined}
        onClose={onClose}
      />
    );
    const { rerender } = render(confirm(() => undefined));
    const focused = document.activeElement;
    const focus = vi.spyOn(HTMLElement.prototype, 'focus');

    rerender(confirm(() => undefined));

    expect(focus).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(focused);
  });

  it('is closed by Escape through the latest callback it handed over, and not an earlier one', async () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = render(dialog(first));

    rerender(dialog(second));
    await userEvent.keyboard('{Escape}');

    expect(second).toHaveBeenCalledTimes(1);
    expect(first).not.toHaveBeenCalled();
  });

  it('keeps the focus it was to give back when the dialog closes', async () => {
    function Page({ tick }: { tick: number }) {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            Open {tick}
          </button>
          <Modal open={open} onClose={() => setOpen(false)} title="Dialog">
            <input aria-label="Field" />
          </Modal>
        </>
      );
    }
    const { rerender } = render(<Page tick={0} />);
    const opener = screen.getByRole('button', { name: 'Open 0' });
    await userEvent.click(opener);

    rerender(<Page tick={1} />);
    await userEvent.keyboard('{Escape}');

    // Not the first field it moved to, and not the body.
    expect(screen.getByRole('button', { name: 'Open 1' })).toHaveFocus();
  });
});

describe('several overlays', () => {
  it('closes only the top one on Escape, and the next one after it', async () => {
    const outer = vi.fn();
    const inner = vi.fn();
    const { rerender } = render(
      <Modal open onClose={outer} title="Outer">
        <p>Outer body</p>
      </Modal>,
    );
    // Opened later, so on top of the first.
    rerender(
      <>
        <Modal open onClose={outer} title="Outer">
          <p>Outer body</p>
        </Modal>
        <ConfirmDialog
          open
          title="Inner"
          body="Inner body"
          confirmLabel="Yes"
          onConfirm={() => undefined}
          onClose={inner}
        />
      </>,
    );

    await userEvent.keyboard('{Escape}');
    expect(inner).toHaveBeenCalledTimes(1);
    expect(outer).not.toHaveBeenCalled();

    rerender(
      <Modal open onClose={outer} title="Outer">
        <p>Outer body</p>
      </Modal>,
    );
    await userEvent.keyboard('{Escape}');
    expect(outer).toHaveBeenCalledTimes(1);
  });
});

describe('Tab in a dialog', () => {
  const nothing = (): void => undefined;
  const button = (name: string): HTMLElement => screen.getByRole('button', { name });

  /** What has the focus, by name, and again after each of so many presses. */
  async function walk(times: number, shift = false): Promise<string[]> {
    const name = (): string => {
      const el = document.activeElement;
      return el?.getAttribute('aria-label') ?? (el === document.body ? 'nothing' : (el?.textContent ?? ''));
    };
    const trail = [name()];
    for (let i = 0; i < times; i += 1) {
      await userEvent.tab({ shift });
      trail.push(name());
    }
    return trail;
  }

  /** A page with a control on either side of where the dialog is written. */
  const page = (dialog: ReactNode) => (
    <>
      <button type="button">Before</button>
      {dialog}
      <button type="button">After</button>
    </>
  );

  const form = (busy = false) => (
    <Modal
      open
      onClose={nothing}
      title="Dialog"
      footer={
        <>
          <button type="button" disabled={busy}>
            Cancel
          </button>
          <button type="button" disabled={busy}>
            Save
          </button>
        </>
      }
    >
      <input aria-label="Field" disabled={busy} />
    </Modal>
  );

  it('goes round in it: from the last control on to the first, and from the first back to the last', async () => {
    render(page(form()));

    expect(await walk(4)).toEqual(['Field', 'Cancel', 'Save', 'Field', 'Cancel']);
    expect(await walk(4, true)).toEqual(['Cancel', 'Field', 'Save', 'Cancel', 'Field']);
  });

  it('passes over what the keyboard does not stop at, at either end', async () => {
    render(
      <Modal
        open
        onClose={nothing}
        title="Dialog"
        footer={
          <button type="button" disabled>
            Save
          </button>
        }
      >
        <button type="button" tabIndex={-1}>
          Not a stop
        </button>
        <input aria-label="Field" />
        <button type="button">Browse</button>
      </Modal>,
    );
    field().focus();

    expect(await walk(3)).toEqual(['Field', 'Browse', 'Field', 'Browse']);
    expect(await walk(3, true)).toEqual(['Browse', 'Field', 'Browse', 'Field']);
  });

  it('selects what is in the field it comes round to, as it does in any other', async () => {
    render(form());
    await userEvent.type(field(), 'abcdef');

    await walk(3);
    expect(field()).toHaveFocus();
    expect([field().selectionStart, field().selectionEnd]).toEqual([0, 6]);
  });

  describe('whose text scrolls', () => {
    /** The text as a browser has it: a box that scrolls takes the focus, and its `tabIndex` is -1. */
    function scrolling(): HTMLElement {
      const text = screen.getByText('A great deal of text').parentElement as HTMLElement;
      text.style.overflow = 'auto';
      text.focus = () => {
        text.tabIndex = -1;
        HTMLElement.prototype.focus.call(text);
        text.removeAttribute('tabindex');
      };
      return text;
    }

    const terms = (link?: ReactNode) => (
      <Modal open onClose={nothing} title="Terms" footer={<button type="button">Agree</button>}>
        <p>A great deal of text</p>
        {link}
      </Modal>
    );

    it('stops at the text itself, which the arrow keys scroll from there', async () => {
      render(terms());
      const text = scrolling();
      expect(button('Agree')).toHaveFocus();

      await userEvent.tab();
      expect(text).toHaveFocus();
    });

    it('stops at what is in the text, if anything, from where the arrow keys scroll it as well', async () => {
      render(terms(<a href="/privacy">Policy</a>));
      scrolling();

      await userEvent.tab();
      expect(screen.getByRole('link', { name: 'Policy' })).toHaveFocus();
    });
  });

  it('stays on the dialog while nothing in it can be pressed, and goes on when something can', async () => {
    const { rerender } = render(page(form()));
    const dialog = screen.getByRole('dialog', { name: 'Dialog' });
    // A browser takes the focus from what is disabled under it, and jsdom does not.
    field().blur();
    rerender(page(form(true)));

    for (const shift of [false, false, true, true]) {
      await userEvent.tab({ shift });
      expect(dialog).toHaveFocus();
    }

    rerender(page(form()));
    await userEvent.tab();
    expect(field()).toHaveFocus();
    // Nor is it a place for the focus any longer, which a press on its text would give it.
    expect(dialog).not.toHaveAttribute('tabindex');
  });

  it('is in the dialog from the start, though nothing in it can be pressed yet', () => {
    render(page(form(true)));

    expect(screen.getByRole('dialog', { name: 'Dialog' })).toHaveFocus();
  });

  it('stays in the dialog on top, and in the one under it once that has closed', async () => {
    function Page() {
      const [asking, setAsking] = useState(false);
      return page(
        <Modal open onClose={nothing} title="Under" footer={<button type="button">Done</button>}>
          <button type="button" onClick={() => setAsking(true)}>
            Ask
          </button>
          <ConfirmDialog
            open={asking}
            title="Top"
            body="Really?"
            confirmLabel="Yes"
            onConfirm={nothing}
            onClose={() => setAsking(false)}
          />
        </Modal>,
      );
    }
    render(<Page />);
    await userEvent.click(button('Ask'));

    expect(await walk(3)).toEqual(['Cancel', 'Yes', 'Cancel', 'Yes']);
    expect(await walk(3, true)).toEqual(['Yes', 'Cancel', 'Yes', 'Cancel']);

    await userEvent.keyboard('{Escape}');
    expect(await walk(3)).toEqual(['Ask', 'Done', 'Ask', 'Done']);
    expect(await walk(3, true)).toEqual(['Done', 'Ask', 'Done', 'Ask']);
  });

  it('goes on into a list that is open over the dialog, and back out of it', async () => {
    render(
      <Modal open onClose={nothing} title="Dialog" footer={<button type="button">Done</button>}>
        <Menu
          label="One"
          ariaLabel="Choice"
          value="one"
          options={[
            { id: 'one', label: 'One' },
            { id: 'two', label: 'Two' },
          ]}
          onSelect={nothing}
        />
      </Modal>,
    );
    const trigger = button('Choice, One');
    await userEvent.keyboard('{Enter}');

    expect(await walk(3)).toEqual(['Choice, One', 'Done', 'One', 'Two']);
    expect(await walk(3, true)).toEqual(['Two', 'One', 'Done', 'Choice, One']);

    await userEvent.keyboard('{Escape}');
    expect(trigger).toHaveFocus();
    expect(await walk(2)).toEqual(['Choice, One', 'Done', 'Choice, One']);
  });

  it('comes into the dialog from the browser’s own bar, though the page behind is first', async () => {
    render(page(form()));
    field().blur();

    // The first stop of the page is Before.
    await userEvent.tab();
    expect(field()).toHaveFocus();
  });

  it('comes back into the dialog from where a script has put the focus, which is let go', async () => {
    render(page(form()));

    button('Before').focus();
    expect(button('Before')).toHaveFocus();
    await userEvent.tab();
    expect(field()).toHaveFocus();
  });

  it('is told to nobody: beside the dialog there is nothing for a screen reader', () => {
    render(form());
    const dialog = screen.getByRole('dialog');
    const beside = [...(dialog.parentElement as HTMLElement).children].filter((el) => el !== dialog);

    expect(beside).toHaveLength(2);
    for (const el of beside) {
      expect(el).toHaveAttribute('aria-hidden', 'true');
      expect(el).toBeEmptyDOMElement();
    }
  });

  it('is the page’s again once the dialog has closed', async () => {
    const { rerender } = render(page(form()));
    rerender(page(null));

    expect(await walk(3)).toEqual(['nothing', 'Before', 'After', 'nothing']);
  });
});
