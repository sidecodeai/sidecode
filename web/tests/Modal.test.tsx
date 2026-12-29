/**
 * The dialogs' focus handling (`Modal.tsx`, shared by `Modal` and
 * `ConfirmDialog`): focus goes to the first field when one opens and back to
 * where it was when it closes, Escape closes only the top one, and a parent
 * that re-renders — handing a new `onClose` every time, as any inline arrow
 * does — moves nothing. An effect that depended on `onClose` would be torn down
 * and set up again by each of those renders, giving focus back to the opener and
 * then to the first field in the middle of what the person is typing, and ending
 * an input method's composition, in every dialog. Both are drawn on the body,
 * whatever they are opened in, on the level popovers share. The page under them
 * neither scrolls nor moves (`holdPage.ts`), and Tab does not go to it
 * (`keepTabIn.ts`).
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { useState, type ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ConfirmDialog, Modal } from '../src/components/Modal';
import { Menu } from '../src/components/Popover';

afterEach(() => {
  vi.restoreAllMocks();
});

const field = (): HTMLInputElement => screen.getByRole('textbox', { name: 'Field' });

/** A stylesheet without its comments: jsdom applies none. */
const styles = (path: string): string =>
  readFileSync(join(process.cwd(), 'src', path), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const sheet = (name: string): string => styles(`components/${name}`);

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

  /** What has the focus, by name. */
  const focused = (): string => {
    const el = document.activeElement;
    return el?.getAttribute('aria-label') ?? (el === document.body ? 'nothing' : (el?.textContent ?? ''));
  };

  /** What has the focus, and again after each of so many presses. */
  async function walk(times: number, shift = false): Promise<string[]> {
    const trail = [focused()];
    for (let i = 0; i < times; i += 1) {
      await userEvent.tab({ shift });
      trail.push(focused());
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

  describe('with a long text', () => {
    const text = 'A great deal of text';

    /** Its height, in a box of 100. jsdom has none, and like Safari gives no focus to a box itself. */
    function measure(height: number): void {
      const box = screen.getByText(text).parentElement as HTMLElement;
      box.style.overflowY = 'auto';
      vi.spyOn(box, 'clientHeight', 'get').mockReturnValue(100);
      vi.spyOn(box, 'scrollHeight', 'get').mockReturnValue(height);
    }

    const terms = (link?: ReactNode) => (
      <Modal
        open
        onClose={nothing}
        title="Terms"
        footer={
          <>
            <button type="button">Not now</button>
            <button type="button">Agree</button>
          </>
        }
      >
        <p>{text}</p>
        {link}
      </Modal>
    );

    it('stops at a text that scrolls, either way round: the arrow keys scroll it from there', async () => {
      render(terms());
      measure(300);

      expect(await walk(4)).toEqual(['Not now', 'Agree', text, 'Not now', 'Agree']);
      expect(await walk(4, true)).toEqual(['Agree', 'Not now', text, 'Agree', 'Not now']);
    });

    it('stops at what is in the text instead, if anything: they scroll it from there as well', async () => {
      render(terms(<a href="/privacy">Policy</a>));
      measure(300);

      expect(await walk(4)).toEqual(['Not now', 'Agree', 'Policy', 'Not now', 'Agree']);
      expect(await walk(4, true)).toEqual(['Agree', 'Not now', 'Policy', 'Agree', 'Not now']);
    });

    it('does not stop at a text that fits', async () => {
      render(terms());
      measure(100);

      expect(await walk(3)).toEqual(['Not now', 'Agree', 'Not now', 'Agree']);
      expect(await walk(3, true)).toEqual(['Agree', 'Not now', 'Agree', 'Not now']);
    });

    it('is still at the text after a look at another window, and leaves nothing on it after that', async () => {
      render(terms());
      measure(300);
      await walk(2);
      const box = document.activeElement as HTMLElement;
      expect(box).toHaveTextContent(text);

      // The window has lost the focus, and nothing else in it has got it.
      fireEvent.blur(box);
      expect(box).toHaveAttribute('tabindex', '-1');

      await userEvent.tab();
      expect(button('Not now')).toHaveFocus();
      expect(box).not.toHaveAttribute('tabindex');
    });
  });

  it('goes on to the buttons, though Safari passes over every one by default', () => {
    render(form());
    const after = screen.getByRole('dialog').nextElementSibling as HTMLElement;
    // From any of them on, the browser's next stop is the one behind the dialog.
    const next = (): string => {
      after.focus();
      return focused();
    };

    expect([focused(), next(), next(), next()]).toEqual(['Field', 'Cancel', 'Save', 'Field']);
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

describe('where a dialog is drawn', () => {
  const nothing = (): void => undefined;
  const shade = (name: string): HTMLElement => {
    const el = screen.getByRole('dialog', { name }).closest<HTMLElement>('.overlay');
    if (!el) throw new Error('no shade');
    return el;
  };

  /** Each kind of dialog, open or not. */
  const kinds = {
    modal: (open: boolean) => (
      <Modal open={open} onClose={nothing} title="It">
        <p>Body</p>
      </Modal>
    ),
    confirmation: (open: boolean) => (
      <ConfirmDialog
        open={open}
        onClose={nothing}
        onConfirm={nothing}
        title="It"
        body="Body"
        confirmLabel="Yes"
      />
    ),
  };

  it.each(Object.entries(kinds))('puts a %s on the body, and nothing where it is written', (_, kind) => {
    const { container } = render(kind(true));

    expect(shade('It').parentElement).toBe(document.body);
    expect(container).toBeEmptyDOMElement();
  });

  it.each(Object.entries(kinds))('draws nothing of a closed %s', (_, kind) => {
    const { container } = render(kind(false));

    expect(container).toBeEmptyDOMElement();
    expect(document.querySelector('.overlay')).toBeNull();
  });

  it('is the same out of a bar of glass on a layer of its own, which would hold it', async () => {
    function Bar() {
      const [open, setOpen] = useState(false);
      return (
        <header style={{ position: 'relative', zIndex: 6, backdropFilter: 'blur(14px)' }}>
          <button type="button" onClick={() => setOpen(true)}>
            Open
          </button>
          <Modal open={open} onClose={() => setOpen(false)} title="Dialog">
            <input aria-label="Field" />
          </Modal>
        </header>
      );
    }
    render(<Bar />);
    const opener = screen.getByRole('button', { name: 'Open' });
    await userEvent.click(opener);

    expect(shade('Dialog').parentElement).toBe(document.body);
    expect(field()).toHaveFocus();
    expect(document.body.style.overflow).toBe('hidden');

    await userEvent.click(field());
    expect(screen.getByRole('dialog', { name: 'Dialog' })).toBeInTheDocument();

    await userEvent.click(shade('Dialog'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
    expect(document.body.style.overflow).toBe('');
  });

  it('is over what was open before it, and under what opens in it', async () => {
    function Page() {
      const [asking, setAsking] = useState(false);
      return (
        <Modal open onClose={nothing}>
          <button type="button" onClick={() => setAsking(true)}>
            Ask
          </button>
          <Modal open={asking} onClose={() => setAsking(false)} title="Dialog">
            <Menu
              label="One"
              ariaLabel="Choice"
              value="one"
              options={[{ id: 'one', label: 'One' }]}
              onSelect={nothing}
            />
          </Modal>
        </Modal>
      );
    }
    render(<Page />);
    const ask = screen.getByRole('button', { name: 'Ask' });
    await userEvent.click(ask);
    await userEvent.click(screen.getByRole('button', { name: /Choice/ }));

    // One level, so the last on the body is the one on top.
    const list = screen.getByRole('listbox', { name: 'Choice' }).closest('.popover-panel');
    const floating = [...document.body.children].filter((el) => el.matches('.overlay, .popover-panel'));
    expect(floating).toEqual([ask.closest('.overlay'), shade('Dialog'), list]);
    const level = /z-index: var\(--z-popover\);/;
    expect(sheet('overlay.css').split('}')[0]).toMatch(level);
    expect(/\n\.popover-panel \{[^}]*\}/.exec(sheet('popover.css'))?.[0]).toMatch(level);
  });
});

describe('the page under a dialog', () => {
  const page = document.documentElement;
  const nothing = (): void => undefined;

  /** A page that is wider by its scroll bar for as long as it does not scroll. */
  function scrollBarOf(px: number): void {
    vi.spyOn(page, 'getBoundingClientRect').mockImplementation(
      () => ({ width: document.body.style.overflow === 'hidden' ? 1440 : 1440 - px }) as DOMRect,
    );
  }

  const keptClear = (): string => page.style.getPropertyValue('--page-bar');

  const dialogs = (first: boolean, second: boolean) => (
    <>
      <Modal open={first} onClose={nothing} title="First">
        One
      </Modal>
      <Modal open={second} onClose={nothing} title="Second">
        Two
      </Modal>
    </>
  );

  it('keeps clear the room its scroll bar had, until the dialog closes', () => {
    scrollBarOf(15);
    const { rerender } = render(dialogs(true, false));
    expect(document.body.style.overflow).toBe('hidden');
    expect(keptClear()).toBe('15px');

    rerender(dialogs(false, false));
    expect(document.body.style.overflow).toBe('');
    expect(keptClear()).toBe('');
  });

  it('keeps nothing clear where the bar lies over the page, or there is none', () => {
    scrollBarOf(0);
    render(dialogs(true, false));
    expect(document.body.style.overflow).toBe('hidden');
    expect(keptClear()).toBe('');
  });

  it.each([
    ['the first', false, true],
    ['the second', true, false],
  ])('is held until the last of two has closed, %s going before it', (_which, first, second) => {
    scrollBarOf(15);
    const { rerender } = render(dialogs(true, true));
    rerender(dialogs(first, second));
    expect(document.body.style.overflow).toBe('hidden');
    expect(keptClear()).toBe('15px');

    rerender(dialogs(false, false));
    expect(document.body.style.overflow).toBe('');
    expect(keptClear()).toBe('');
  });

  it('stays where it is, and so does what is placed by the edge of the window', () => {
    const rule = (path: string, selector: string): string =>
      styles(path).split(`\n${selector} {`)[1]?.split('}')[0] ?? '';
    expect(rule('styles/tokens.css', ':root')).toMatch(/--page-bar: 0px;/);
    expect(rule('styles/base.css', 'body')).toMatch(/padding-right: var\(--page-bar\)/);
    expect(rule('features/live/live.css', '.popover-panel.live-panel')).toMatch(
      /right: calc\([^;]*\+ var\(--page-bar\)\)/,
    );
    const notice = rule('components/staleBuildNotice.css', '.stale-notice.popover-panel');
    expect(notice).toMatch(/left: calc\(50% - var\(--page-bar\) \/ 2\)/);
    expect(notice).toMatch(/max-width: calc\(100% - [^;]* - var\(--page-bar\)\)/);
  });
});

describe('a dialog that cannot be closed just now', () => {
  it('keeps the focus in it through a press on its shade', async () => {
    render(
      <Modal open onClose={() => undefined} title="Dialog">
        <input aria-label="Field" />
      </Modal>,
    );
    const inside = screen.getByRole('dialog');
    expect(field()).toHaveFocus();

    await userEvent.click(inside.closest('.overlay') as HTMLElement);

    expect(inside).toBeInTheDocument();
    expect(field()).toHaveFocus();
  });
});

describe('the shape of a dialog', () => {
  it('has the corner of a card, and stands square on the foot of a phone', () => {
    render(
      <Modal open onClose={vi.fn()} title="Dialog">
        <input aria-label="Field" />
      </Modal>,
    );
    expect(screen.getByRole('dialog')).toHaveClass('modal', 'squircle');

    const overlay = sheet('overlay.css');
    expect(overlay).toMatch(/\.modal \{\s*--r: var\(--r-card\);/);
    const phone = overlay.slice(overlay.indexOf('@media (max-width: 640px)'));
    expect(phone).toMatch(/\.modal \{[^}]*border-bottom-right-radius: 0;\s*border-bottom-left-radius: 0;/);
  });

  it('is made of what a page’s card is, solid, so that a white field stands out on it', () => {
    const overlay = sheet('overlay.css');
    const material = /\n\.modal \{([^}]*)\}/.exec(overlay)?.[1];
    expect(material).toMatch(/background: var\(--sheet-solid\);/);
    expect(material).toMatch(/box-shadow: var\(--contrast-line\), var\(--sheet-rims\), var\(--shadow-modal\);/);
    expect(overlay).not.toMatch(/\n\s*\.modal[^{]*\{[^}]*(?:backdrop-filter|background: var\(--surface\))/);
    expect(sheet('ui.css')).toMatch(/\n\.field \{[^}]*background: var\(--surface\);/);
  });

  it('wears the ring of its text, whose own the fade at the text’s edges would cut away', () => {
    const overlay = sheet('overlay.css');
    expect(overlay).toMatch(/\n\.modal-body \{[^}]*mask: var\(--dissolve\);/);
    const ring = /\.modal:focus-visible,\s*\.modal:has\(> \.modal-body:focus-visible\) \{([^}]*)\}/.exec(overlay)?.[1];
    // Inside the edge, which on a phone is the window's.
    expect(ring).toMatch(/outline: 2px solid var\(--ink\);\s*outline-offset: -2px;/);
  });

  it('has its buttons together at the end of the line, with no line drawn over them', () => {
    const foot = /\n\.modal-foot \{([^}]*)\}/.exec(sheet('overlay.css'))?.[1];
    expect(foot).toMatch(/justify-content: flex-end;\s*gap: var\(--sp-2\);/);
    expect(foot).not.toMatch(/border/);
  });

  it('asks in red about what cannot be taken back, and in ink about anything else', () => {
    const ask = (danger: boolean) =>
      render(
        <ConfirmDialog
          open
          title="Sure?"
          body="It goes."
          confirmLabel="Go on"
          danger={danger}
          onClose={vi.fn()}
          onConfirm={vi.fn()}
        />,
      );
    const goOn = () => screen.getByRole('button', { name: 'Go on' });

    const { unmount } = ask(true);
    expect(goOn()).toHaveClass('danger-glass');
    unmount();
    ask(false);
    expect(goOn()).toHaveClass('ink-glass');
  });
});
