/**
 * What a press outside closes hears that press in one way (`usePagePress.ts`): a popover, a panel
 * placed beside its button, one under the header's controls, and a row's menu. A button that cannot
 * be pressed gives the page the pointer alone, and no mouse event after it. A finger going down is
 * as likely to scroll, so it closes nothing before it is lifted.
 */
import { useCallback, useRef, useState, type ReactNode } from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ContextMenu } from '../src/components/ContextMenu';
import { Popover } from '../src/components/Popover';
import { useAnchoredPanel } from '../src/components/useAnchoredPanel';
import { HeaderPanel } from '../src/features/chat/header/HeaderPanel';

const nothing = (): void => undefined;

function Anchored({ onClose }: { onClose: () => void }) {
  const anchor = useRef<HTMLButtonElement>(null);
  const panel = useAnchoredPanel({ anchor, side: 'bottom', align: 'start', onClose });
  return (
    <>
      <button type="button" ref={anchor}>
        Opener
      </button>
      <div className="popover-panel" ref={panel}>
        Words
      </div>
    </>
  );
}

function UnderHeader({ onClose }: { onClose: () => void }) {
  const controls = useRef<HTMLDivElement>(null);
  return (
    <div ref={controls}>
      <HeaderPanel id="panel" name="Panel" within={controls} giveFocusBack={nothing} onClose={onClose}>
        Words
      </HeaderPanel>
    </div>
  );
}

const RowMenu = ({ onClose }: { onClose: () => void }) => (
  <ContextMenu
    at={{ x: 0, y: 0 }}
    anchor={document.body}
    label="Row"
    items={[{ id: 'words', label: 'Words', onSelect: nothing }]}
    onClose={onClose}
  />
);

/** A page under what is open on it, with a button that cannot be pressed. */
function Page({ open }: { open: (onClose: () => void) => ReactNode }) {
  const [shown, setShown] = useState(true);
  const close = useCallback(() => setShown(false), []);
  return (
    <>
      {shown ? open(close) : null}
      <button type="button" disabled>
        Send
      </button>
      <p>Elsewhere</p>
    </>
  );
}

const panel = (): Element | null => document.querySelector('.popover-panel');

describe.each<[string, (onClose: () => void) => ReactNode]>([
  ['a popover', () => <Popover label="Opener">{() => <p>Words</p>}</Popover>],
  ['a panel placed beside its button', (onClose) => <Anchored onClose={onClose} />],
  ['a panel under the header', (onClose) => <UnderHeader onClose={onClose} />],
  ['a row’s menu', (onClose) => <RowMenu onClose={onClose} />],
])('%s', (kind, open) => {
  async function show(): Promise<void> {
    render(<Page open={open} />);
    if (kind === 'a popover') await userEvent.click(screen.getByRole('button', { name: 'Opener' }));
    expect(panel()).toBeInTheDocument();
  }

  it('closes for a press on a button that cannot be pressed', async () => {
    await show();
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(panel()).toBeNull();
  });

  it('closes for a pen as for a mouse', async () => {
    await show();
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Send' }), { pointerType: 'pen' });
    expect(panel()).toBeNull();
  });

  it.each([
    ['words', () => screen.getByText('Elsewhere')],
    ['a button that cannot be pressed', () => screen.getByRole('button', { name: 'Send' })],
  ])('closes for a tap on %s, and not yet for the finger going down', async (_, find) => {
    await show();
    const user = userEvent.setup();
    const target = find();
    await user.pointer({ keys: '[TouchA>]', target });
    expect(panel()).toBeInTheDocument();
    await user.pointer({ keys: '[/TouchA]', target });
    expect(panel()).toBeNull();
  });

  it('stays when the finger is lifted that was down before it opened, as one is that holds a row', async () => {
    const finger = { pointerType: 'touch', pointerId: 7 };
    fireEvent.pointerDown(document.body, finger);
    await show();
    fireEvent.pointerUp(document.body, finger);
    expect(panel()).toBeInTheDocument();

    // The browser may give the next one the same number.
    fireEvent.pointerDown(screen.getByText('Elsewhere'), finger);
    fireEvent.pointerUp(screen.getByText('Elsewhere'), finger);
    expect(panel()).toBeNull();
  });

  it('stays while a finger scrolls what is under it', async () => {
    await show();
    const elsewhere = screen.getByText('Elsewhere');
    // The browser takes the finger over for the scroll: it says so, and makes no mouse event of it.
    fireEvent.pointerDown(elsewhere, { pointerType: 'touch' });
    fireEvent.touchStart(elsewhere);
    fireEvent.pointerMove(elsewhere, { pointerType: 'touch' });
    fireEvent.pointerCancel(elsewhere, { pointerType: 'touch' });
    fireEvent.touchMove(elsewhere);
    fireEvent.touchEnd(elsewhere);
    expect(panel()).toBeInTheDocument();
  });

  it('stays for a press in it, by the mouse or by a finger', async () => {
    await show();
    const words = screen.getByText('Words');
    await userEvent.setup().pointer({ keys: '[MouseLeft>]', target: words });
    fireEvent.pointerDown(words, { pointerType: 'touch' });
    fireEvent.pointerUp(words, { pointerType: 'touch' });
    expect(panel()).toBeInTheDocument();
  });
});
