/**
 * A dialog opened from something that floats: a popover, a row's context menu,
 * the account menu. Every dialog is on the body (`Modal.tsx`), so a press in one
 * is outside the panel it came from. A panel that stays open under its dialog
 * must not close for that press, since the dialog would go with it and the
 * button under the pointer would never be clicked; a menu has closed before its
 * dialog opens, and has nothing left to close.
 */
import { useState, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { MemoryRouter } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ContextMenu } from '../src/components/ContextMenu';
import { Modal } from '../src/components/Modal';
import { Popover } from '../src/components/Popover';
import { useContextMenu } from '../src/components/useContextMenu';
import { AccountButton } from '../src/features/account-menu/AccountButton';
import { useAuth } from '../src/stores/auth';
import { useConnection } from '../src/stores/connection';
import { strings } from '../src/strings';

afterEach(() => vi.restoreAllMocks());

const button = (name: string | RegExp): HTMLElement => screen.getByRole('button', { name });
const panel = (): Element | null => document.querySelector('.popover-panel');
const dialog = (): HTMLElement | null => screen.queryByRole('dialog');
const shade = (): HTMLElement => dialog()?.closest<HTMLElement>('.overlay') as HTMLElement;

interface QuestionProps {
  open: boolean;
  onClose: () => void;
  onAnswer?: () => void;
}

function Question({ open, onClose, onAnswer }: QuestionProps) {
  return (
    <Modal
      open={open}
      // Drawn at once, as a browser has done by the time a press that closes the
      // dialog reaches the document.
      onClose={() => flushSync(onClose)}
      title="Sure?"
      footer={
        <button type="button" onClick={onAnswer}>
          Answer
        </button>
      }
    >
      <input aria-label="Reason" />
    </Modal>
  );
}

/** A panel with a button that asks a question, which the panel's own content holds. */
function Panel({ onAnswer }: { onAnswer?: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setAsking(true)}>
        Ask
      </button>
      <Question open={asking} onClose={() => setAsking(false)} onAnswer={onAnswer} />
    </>
  );
}

const page = (inside: ReactNode) => (
  <>
    <Popover label="More" ariaLabel="More">
      {() => inside}
    </Popover>
    <p>Elsewhere</p>
  </>
);

async function askFromPanel(onAnswer?: () => void): Promise<void> {
  render(page(<Panel onAnswer={onAnswer} />));
  await userEvent.click(button('More'));
  await userEvent.click(button('Ask'));
  expect(dialog()).toBeInTheDocument();
}

describe('a dialog the content of a popover opens', () => {
  it('keeps the panel under it through every press in it, so its buttons work', async () => {
    const answered = vi.fn();
    await askFromPanel(answered);

    await userEvent.click(screen.getByRole('heading', { name: 'Sure?' }));
    await userEvent.click(screen.getByRole('textbox', { name: 'Reason' }));
    await userEvent.click(button('Answer'));

    expect(answered).toHaveBeenCalledTimes(1);
    expect(dialog()).toBeInTheDocument();
    expect(panel()).toBeInTheDocument();
  });

  it('closes alone for a press on its shade, with focus back on what opened it', async () => {
    await askFromPanel();

    await userEvent.click(shade());

    expect(dialog()).toBeNull();
    expect(panel()).toBeInTheDocument();
    expect(button('Ask')).toHaveFocus();
  });

  it('closes alone on Escape, and the panel on the next one', async () => {
    await askFromPanel();

    await userEvent.keyboard('{Escape}');
    expect(dialog()).toBeNull();
    expect(panel()).toBeInTheDocument();

    await userEvent.keyboard('{Escape}');
    expect(panel()).toBeNull();
    expect(button('More')).toHaveFocus();
  });

  it('leaves the panel to close for a press on the page once it is gone', async () => {
    await askFromPanel();
    await userEvent.keyboard('{Escape}');

    await userEvent.click(screen.getByText('Elsewhere'));

    expect(panel()).toBeNull();
  });
});

describe('a dialog the page opens while a popover is open', () => {
  it('keeps the panel under it the same way', async () => {
    function Page() {
      const [asking, setAsking] = useState(false);
      return (
        <>
          {page(
            <button type="button" onClick={() => setAsking(true)}>
              Ask
            </button>,
          )}
          <Question open={asking} onClose={() => setAsking(false)} />
        </>
      );
    }
    render(<Page />);
    await userEvent.click(button('More'));
    await userEvent.click(button('Ask'));

    await userEvent.click(screen.getByRole('textbox', { name: 'Reason' }));
    expect(panel()).toBeInTheDocument();

    fireEvent.mouseDown(shade());
    expect(dialog()).toBeNull();
    expect(panel()).toBeInTheDocument();
  });
});

describe('a popover opened in a dialog', () => {
  it('closes for a press elsewhere in the dialog, which stays', async () => {
    render(
      <Modal open onClose={vi.fn()} title="Sure?">
        {page(<p>List</p>)}
      </Modal>,
    );
    await userEvent.click(button('More'));
    expect(panel()).toBeInTheDocument();

    await userEvent.click(screen.getByText('Elsewhere'));

    expect(panel()).toBeNull();
    expect(dialog()).toBeInTheDocument();
  });
});

describe('a dialog an item of a menu opens', () => {
  /** Presses in the open dialog, then Escape: focus goes back to `opener`. */
  async function pressInsideThenLeave(opener: HTMLElement): Promise<void> {
    expect(screen.queryByRole('menu')).toBeNull();
    const open = dialog();

    fireEvent.mouseDown(screen.getByRole('dialog'));
    expect(dialog()).toBe(open);
    expect(open).toContainElement(document.activeElement as HTMLElement);

    await userEvent.keyboard('{Escape}');
    expect(dialog()).toBeNull();
    expect(opener).toHaveFocus();
  }

  it('is left alone by the context menu of a row, which has gone', async () => {
    function Row() {
      const [asking, setAsking] = useState(false);
      const menu = useContextMenu(true);
      return (
        <li {...menu.triggerProps}>
          <button type="button">Open</button>
          {menu.at && menu.anchor ? (
            <ContextMenu
              at={menu.at}
              anchor={menu.anchor}
              label="Row"
              items={[{ id: 'ask', label: 'Ask', onSelect: () => setAsking(true) }]}
              onClose={menu.close}
            />
          ) : null}
          <Question open={asking} onClose={() => setAsking(false)} />
        </li>
      );
    }
    render(<Row />);
    button('Open').focus();
    await userEvent.keyboard('{ContextMenu}');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Ask' }));

    await pressInsideThenLeave(button('Open'));
  });

  it('is left alone by the account menu, which has gone', async () => {
    useAuth.setState({ status: 'signed-in', username: 'alice', role: 'admin' });
    useConnection.setState({ status: 'open' });
    render(
      <MemoryRouter>
        <AccountButton place="topbar" />
      </MemoryRouter>,
    );
    const account = button(strings.accountMenu.button('alice'));
    await userEvent.click(account);
    await userEvent.click(screen.getByRole('menuitem', { name: strings.settings.signOut }));

    await pressInsideThenLeave(account);
  });
});
